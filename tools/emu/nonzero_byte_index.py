# SPDX-License-Identifier: GPL-3.0-or-later
"""The 0x60b5f0 nonzero byte index of game.exe 1.14d, against a model
transcribed from its disassembly.

Run: cd tools/emu && .venv/bin/python nonzero_byte_index.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_0060b5f0

`FUN_0060b5f0` (65 bytes, 0x60b5f0..0x60b630) takes one stack word and leaves
with `RET 0x4`. `EDI` names a 0x104 byte destination and the incoming `EDX` a
256 byte source; over 256 passes a nonzero source byte writes the running count
into the destination at that index and writes the index into the stack word's
list at the running count, and the two dwords at `+0x100` take 0x100 and the
count.

    0060b5f0  PUSH EBP
    0060b5f1  MOV EBP,ESP
    0060b5f3  PUSH EBX
    0060b5f4  MOV EBX,dword ptr [EBP + 0x8]    ; the stack word: the list
    0060b5f7  PUSH ESI
    0060b5f8  MOV ESI,EDX                       ; the source
    0060b5fa  XOR EAX,EAX                       ; the index
    0060b5fc  XOR ECX,ECX                       ; the count
    0060b5fe  SUB ESI,EDI                       ; the source less the destination
    0060b600  LEA EDX,[EAX + EDI*0x1]           ; the destination slot
    0060b603  CMP byte ptr [ESI + EDX*0x1],0x0  ; the source byte
    0060b607  JZ 0x0060b611
    0060b609  MOV byte ptr [EDX],CL             ; the position at that index
    0060b60b  MOV byte ptr [ECX + EBX*0x1],AL   ; the index at that position
    0060b60e  ADD ECX,0x1
    0060b611  ADD EAX,0x1
    0060b614  CMP EAX,0x100
    0060b619  JL 0x0060b600
    0060b61b  MOV dword ptr [EDI + 0x100],0x100
    0060b625  POP ESI
    0060b626  MOV dword ptr [EBX + 0x100],ECX   ; the count
    0060b62c  POP EBX
    0060b62d  POP EBP
    0060b62e  RET 0x4

`XrefsTo 0x60b5f0` on 2026-12-10 lists no reference, call or data. The source is
reached as `[ESI + EDX]` with `ESI = EDX - EDI` and `EDX = EDI + index`, so the
load lands on the incoming `EDX` plus the index while the store lands on `EDI`
plus it. The observables are the seven registers, `ESP`, the 0x20 bytes below
and at the entry `ESP`, the destination, the list, the source and a guard
buffer. `--mutation-check` plants one defect at a time in the model and requires
each of them to be caught. Checks game.exe only.
"""
import argparse
import hashlib
import os
import random
import struct
from pathlib import Path

from unicorn import x86_const
from unicorn.x86_const import (UC_X86_REG_EIP, UC_X86_REG_ESP)

import emu

FUNC = 0x60B5F0
NAME = "nonzero_byte_index"
PASSES = 0x100
BLOCK = 0x104                              # the two byte tables and their dword
DEST = emu.HEAP + 0x40000                  # the buffer EDI names
LIST = emu.HEAP + 0x50000                  # the buffer the stack word names
SOURCE = emu.HEAP + 0x60000                # the 256 bytes EDX names
GUARD = emu.HEAP + 0x70000                 # a buffer the entry must not touch
SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
STOCK = bytes.fromhex("55"                # PUSH EBP
                      "8bec"              # MOV EBP,ESP
                      "53"                # PUSH EBX
                      "8b5d08"            # MOV EBX,[EBP+0x8]
                      "56"                # PUSH ESI
                      "8bf2"              # MOV ESI,EDX
                      "33c0"              # XOR EAX,EAX
                      "33c9"              # XOR ECX,ECX
                      "2bf7"              # SUB ESI,EDI
                      "8d1438"            # LEA EDX,[EAX + EDI*0x1]
                      "803c1600"          # CMP byte ptr [ESI + EDX*0x1],0x0
                      "7408"              # JZ 0x60b611
                      "880a"              # MOV byte ptr [EDX],CL
                      "880419"            # MOV byte ptr [ECX + EBX*0x1],AL
                      "83c101"            # ADD ECX,0x1
                      "83c001"            # ADD EAX,0x1
                      "3d00010000"        # CMP EAX,0x100
                      "7ce5"              # JL 0x60b600
                      "c787"              # MOV dword ptr [EDI+0x100],0x100
                      "00010000"          # the +0x100 displacement
                      "00010000"          # the 0x100 immediate
                      "5e"                # POP ESI
                      "898b00010000"      # MOV dword ptr [EBX+0x100],ECX
                      "5b"                # POP EBX
                      "5d"                # POP EBP
                      "c20400")           # RET 0x4
assert len(STOCK) == 0x60B631 - FUNC, f"STOCK is {len(STOCK)} bytes"
MASK = 0xFFFFFFFF
BYTE_MASK = 0xFF
CALL_LIMIT = 20000
STACK_WINDOW = 0x20
SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000
ENTRY_ESP = SP_INIT - 8                    # the return word plus one stack word
ESP_AFTER_RET = ENTRY_ESP + 4 + 4          # RET 0x4 pops the return and the word
SAVED_EBP = 28                             # ENTRY_ESP - 0x4
SAVED_EBX = 24                             # ENTRY_ESP - 0x8
SAVED_ESI = 20                             # ENTRY_ESP - 0xc
STACK_WORD = 4                             # ENTRY_ESP + 0x4
REGISTERS = ("eax", "ebx", "ecx", "edx", "esi", "edi", "ebp")


def pattern(size, seed):
    """A buffer with no zero byte in it, so a written 0 shows anywhere."""
    return bytes((((i * 7 + seed) & 0x7F) | 0x80) for i in range(size))


def dword(value):
    return struct.pack("<I", value & MASK)


def incoming_of(seed):
    """The registers the entry sees."""
    low = seed & 0xFFFF
    return {"eax": 0x1A000000 + low, "ebx": 0x2B000000 + low,
            "ecx": 0x3C000000 + low, "edx": 0x4D000000 + low,
            "esi": 0x5E000000 + low, "edi": 0x6F000000 + low,
            "ebp": 0x7FFE0000 + low}


def source_of(seed, holes):
    """The 256 source bytes: the pattern with the case's indices cleared."""
    buf = bytearray(pattern(PASSES, seed))
    for index in holes:
        buf[index] = 0
    return bytes(buf)


def fixed_cases():
    """Six shapes: every byte set, none set, the first and last index, a
    middle run of holes and a hole pattern that fills the list exactly."""
    return [(1, DEST, LIST, ()),
            (2, DEST, LIST, tuple(range(PASSES))),
            (3, DEST, LIST, (0,)),
            (4, DEST, LIST, (0xFF,)),
            (5, DEST, LIST, (0, 1, 2, 0x7F, 0x80, 0xFE, 0xFF)),
            (6, LIST, DEST, tuple(range(0, PASSES, 2)))]


def random_case(rng):
    """Two distinct buffers, one as the destination and one as the list, and up
    to nine cleared source indices."""
    holes = tuple(sorted(rng.sample(range(PASSES), rng.randint(0, 9))))
    dest_at, list_at = rng.sample((DEST, LIST), 2)
    return (rng.getrandbits(24), dest_at, list_at, holes)


def model(case, mutation=None):
    """What the entry should leave: the registers, ESP, the two stack windows,
    the destination, the list, the source and the guard."""
    (seed, dest_at, list_at, holes) = case
    incoming = incoming_of(seed)
    registers = dict(incoming)
    source = source_of(seed, tuple(holes))

    passes = PASSES if mutation != "passes_are_255" else PASSES - 1
    if mutation == "passes_are_one":
        passes = 1
    count = 0
    dest = bytearray(pattern(BLOCK, seed))
    listing = bytearray(pattern(BLOCK, seed))
    # the destination buffers carry the pattern with no hole, so reading them
    # instead of the source sets the byte on every pass
    read_from = pattern(PASSES, seed) if mutation == "source_base_is_the_destination" else source
    for index in range(passes):
        if mutation == "zero_test_inverted":
            taken = read_from[index] == 0
        else:
            taken = read_from[index] != 0
        if not taken:
            if mutation == "count_grows_on_every_pass":
                count += 1        # the defect: a skipped pass counts too
            continue
        position = count
        if mutation == "store_dropped":
            pass
        elif mutation == "store_is_the_index":
            dest[index] = index & BYTE_MASK
        else:
            dest[index] = position & BYTE_MASK
        if mutation != "list_not_written":
            stored = (position if mutation == "list_is_the_position"
                      else index) & BYTE_MASK
            if position < BLOCK:      # past the block the store is unobserved
                listing[position] = stored
        if mutation == "count_grows_on_every_pass":
            count += 1            # a taken pass counts once, as the stock does
        elif mutation != "count_not_incremented":
            count += 1

    registers["eax"] = passes
    # POP EBX at 0x60b62c and POP EBP at 0x60b62d restore the incoming pair, so
    # only EAX, ECX, EDX and EDI leave the entry changed
    registers["ecx"] = count
    registers["edx"] = (dest_at + passes - 1) & MASK
    registers["esi"] = incoming["esi"]      # POP ESI at 0x60b625 restores it
    registers["edi"] = dest_at
    if mutation == "eax_clobbered":
        registers["eax"] = 0
    if mutation == "ebx_clobbered":
        registers["ebx"] = 0
    if mutation == "ecx_clobbered":
        registers["ecx"] = 0
    if mutation == "edx_clobbered":
        registers["edx"] = 0
    if mutation == "esi_clobbered":
        registers["esi"] = 0
    if mutation == "edi_clobbered":
        registers["edi"] = 0
    if mutation == "ebp_clobbered":
        registers["ebp"] = 0

    if mutation == "size_word_missing":
        pass
    elif mutation == "size_word_is_the_count":
        dest[0x100:0x104] = dword(count)
    else:
        dest[0x100:0x104] = dword(PASSES)
    if mutation == "count_word_missing":
        pass
    elif mutation == "count_word_is_the_size":
        listing[0x100:0x104] = dword(PASSES)
    else:
        listing[0x100:0x104] = dword(count)

    below = bytearray(pattern(STACK_WINDOW, seed))
    if mutation != "saved_ebp_missing":
        below[SAVED_EBP:SAVED_EBP + 4] = dword(incoming["ebp"])
    if mutation != "saved_ebx_missing":
        below[SAVED_EBX:SAVED_EBX + 4] = dword(incoming["ebx"])
    if mutation != "saved_esi_missing":
        below[SAVED_ESI:SAVED_ESI + 4] = dword(incoming["esi"])
    if mutation == "below_written":
        below[0:4] = dword(0)

    above = bytearray(pattern(STACK_WINDOW, seed))
    above[0:4] = dword(emu.RET_MAGIC)
    above[STACK_WORD:STACK_WORD + 4] = dword(list_at)
    if mutation == "above_written":
        above[0:4] = dword(0)

    source_block = source + pattern(BLOCK - PASSES, seed)
    if mutation == "source_written":
        source_block = b"\x00" + source_block[1:]
    guard = pattern(0x20, seed)
    if mutation == "guard_written":
        guard = b"\x00" * 4 + guard[4:]

    if mutation == "ret_is_not_four":
        esp = ENTRY_ESP + 4
    elif mutation == "esp_off_by_four":
        esp = ESP_AFTER_RET + 4
    else:
        esp = ESP_AFTER_RET
    return {"registers": dict((n, registers[n]) for n in REGISTERS),
            "esp": esp, "below": bytes(below), "above": bytes(above),
            "dest": bytes(dest), "list": bytes(listing),
            "source": source_block, "guard": guard}


MUTATIONS = ("passes_are_255", "passes_are_one", "zero_test_inverted",
             "store_dropped", "store_is_the_index", "list_not_written",
             "list_is_the_position", "count_not_incremented",
             "count_grows_on_every_pass", "size_word_missing",
             "size_word_is_the_count", "count_word_missing",
             "count_word_is_the_size", "source_base_is_the_destination",
             "eax_clobbered", "ebx_clobbered", "ecx_clobbered",
             "edx_clobbered", "esi_clobbered", "edi_clobbered",
             "ebp_clobbered", "saved_ebp_missing", "saved_ebx_missing",
             "saved_esi_missing", "ret_is_not_four", "esp_off_by_four",
             "below_written", "above_written", "source_written",
             "guard_written")


def describe(key, got, want):
    """A short line naming the first difference of an observable."""
    if key == "registers":
        for name in want:
            if got[name] != want[name]:
                return (f"{name}: got=0x{got[name]:08x} want=0x{want[name]:08x}")
        return "registers differ but no field does"
    if isinstance(got, int) and isinstance(want, int):
        return f"got=0x{got:08x} want=0x{want:08x}"
    for index in range(min(len(got), len(want))):
        if got[index] != want[index]:
            return (f"first difference at +0x{index:x}: got=0x{got[index]:02x} "
                    f"want=0x{want[index]:02x} (length {len(got)}/{len(want)})")
    return f"length got={len(got)} want={len(want)}"


class Rig:
    """One emulator running the entry on buffers the case seeds."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        machine = self.machine
        if bytes(machine.read(FUNC, len(STOCK))) != STOCK:
            raise SystemExit(f"FUN_{FUNC:08x} does not carry the {len(STOCK)} body "
                             f"bytes the oracle rebuilds")

    def run(self, case):
        """(the seed, the destination, the list, the cleared source indices)."""
        machine = self.machine
        mu = machine.mu
        (seed, dest_at, list_at, holes) = case
        holes = tuple(holes)
        registers = dict(incoming_of(seed))
        source = source_of(seed, holes)
        mu.mem_write(DEST, pattern(BLOCK, seed))
        mu.mem_write(LIST, pattern(BLOCK, seed))
        mu.mem_write(SOURCE, pattern(BLOCK, seed))
        mu.mem_write(GUARD, pattern(0x20, seed))
        mu.mem_write(SOURCE, source + pattern(BLOCK - PASSES, seed))
        mu.mem_write(dest_at, pattern(BLOCK, seed))
        mu.mem_write(list_at, pattern(BLOCK, seed))
        mu.mem_write(ENTRY_ESP - STACK_WINDOW, pattern(STACK_WINDOW, seed))
        mu.mem_write(ENTRY_ESP, pattern(STACK_WINDOW, seed))
        registers.update({"edx": SOURCE, "edi": dest_at})
        machine.call(FUNC, list_at, limit=CALL_LIMIT, regs=registers)
        return {"registers": dict(
                    (name, mu.reg_read(getattr(x86_const,
                                               "UC_X86_REG_" + name.upper())))
                    for name in REGISTERS),
                "esp": mu.reg_read(UC_X86_REG_ESP),
                "below": bytes(mu.mem_read(ENTRY_ESP - STACK_WINDOW,
                                           STACK_WINDOW)),
                "above": bytes(mu.mem_read(ENTRY_ESP, STACK_WINDOW)),
                "dest": bytes(mu.mem_read(dest_at, BLOCK)),
                "list": bytes(mu.mem_read(list_at, BLOCK)),
                "source": bytes(mu.mem_read(SOURCE, BLOCK)),
                "guard": bytes(mu.mem_read(GUARD, 0x20))}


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
                        f"dest=0x{case[1]:08x} list=0x{case[2]:08x} "
                        f"holes={len(case[3])} "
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
    fixed = len(fixed_cases())
    print(f"ok: {max(options.count, fixed)} cases for FUN_{FUNC:08x} {NAME} "
          f"({fixed} of them fixed)")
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