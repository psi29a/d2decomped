# SPDX-License-Identifier: GPL-3.0-or-later
"""The 0x60b640 mask bit index of game.exe 1.14d, against a model
transcribed from its disassembly.

Run: cd tools/emu && .venv/bin/python mask_bit_index.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: 0060b640

`FUN_0060b640` (316 bytes, 0x60b640..0x60b77c) takes `ECX` as the list, `EDX`
as eight mask words and one stack word as the destination. It first lays the
256 bits of the mask out as 256 bytes in its frame, then over 256 passes a set
bit writes the running count into the destination at that index and writes the
index into the list at the running count, and the two dwords at `+0x100` take
0x100 and the count. The frame carries a stack cookie at `[EBP-4]` which the
entry checks with `CALL 0x681a48` before it leaves with `RET 0x4`.

    0060b649  MOV EAX,dword ptr [0x00749de0]  ; the cookie
    0060b64e  XOR EAX,EBP
    0060b650  MOV dword ptr [EBP + -0x4],EAX
    0060b65f  MOV EDI,EDX                     ; the mask
    0060b668  LEA EBX,[EBP + 0xfffffefc]      ; the byte table less one
    0060b66e  SUB EBX,EAX                     ; EAX is 1 here
    0060b670  MOV dword ptr [EBP + 0xfffffef0],ECX   ; the list
    0060b676  MOV dword ptr [EBP + 0xfffffef8],EDX   ; the index, 0
    0060b688  MOV EBX,EDX                     ; the bit
    0060b68a  AND EDX,0x1f                    ; the bit in its word
    0060b68d  SAR EBX,0x5
    0060b690  MOV EBX,dword ptr [EDI + EBX*0x4]      ; the mask word
    0060b693  TEST dword ptr [EDX*0x4 + 0x6ce268],EBX ; 1 << (bit & 31)
    0060b6a0  SETNZ DL
    0060b6a3  MOV byte ptr [EBX + EAX*0x1],DL        ; the bit as a byte
    0060b700  MOV EDX,dword ptr [EBP + 0xfffffef8]
    0060b706  ADD EDX,0x4
    0060b712  CMP EAX,0x101
    0060b717  MOV dword ptr [EBP + 0xfffffef8],EDX
    0060b71d  JL 0x0060b688
    0060b723  MOV EDI,dword ptr [EBP + 0xfffffef4]   ; the destination
    0060b729  MOV EBX,dword ptr [EBP + 0xfffffef0]   ; the list
    0060b72f  LEA ESI,[EBP + 0xfffffefc]
    0060b735  XOR EAX,EAX                            ; the index
    0060b737  XOR ECX,ECX                            ; the count
    0060b739  SUB ESI,EDI
    0060b740  LEA EDX,[EAX + EDI*0x1]                ; the destination slot
    0060b743  CMP byte ptr [ESI + EDX*0x1],0x0       ; the bit byte
    0060b747  JZ 0x0060b751
    0060b749  MOV byte ptr [EDX],CL                  ; the count at that index
    0060b74b  MOV byte ptr [ECX + EBX*0x1],AL        ; the index at that count
    0060b74e  ADD ECX,0x1
    0060b751  ADD EAX,0x1
    0060b754  CMP EAX,0x100
    0060b759  JL 0x0060b740
    0060b75b  MOV dword ptr [EDI + 0x100],0x100
    0060b765  MOV dword ptr [EBX + 0x100],ECX        ; the count
    0060b76b  MOV ECX,dword ptr [EBP + -0x4]
    0060b76e  POP EDI
    0060b76f  POP ESI
    0060b770  XOR ECX,EBP
    0060b772  POP EBX
    0060b773  CALL 0x00681a48                        ; __security_check_cookie
    0060b778  MOV ESP,EBP
    0060b77a  POP EBP
    0060b77b  RET 0x4

`XrefsTo 0x60b640` on 2026-12-13 lists one call, 0x60c849 in `FUN_0060bff0`.
The bit test reads the 32 dwords at 0x6ce268, which hold 1 << n, so the entry
tests bit `n` of `EDX` for each of the 256 indices. The three `POP`s run
before the `CALL`, so the return address of `0x60b773` lands in the slot the
`EBX` push freed and `ECX` leaves the entry holding the cookie. The
observables are the seven registers, `ESP`, the 0x20 bytes at the entry
`ESP`, the 0x130 bytes below it (the three pushed slots, the four frame
dwords, the 256 bit bytes, the cookie slot and the saved `EBP`), the
destination, the list, the mask and the cookie global. `--mutation-check` plants one defect at a time in
the model and requires each of them to be caught. Checks game.exe only.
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

FUNC = 0x60B640
NAME = "mask_bit_index"
CHECK_COOKIE = 0x681A48                       # called, left as game.exe has it
BIT_TABLE = 0x6CE268                          # 1 << n, read by the entry
COOKIE = 0x749DE0                             # __security_cookie
CELLS = 0x100                                 # the mask is 256 bits wide
WORDS = CELLS // 32
BLOCK = 0x120                                 # the two buffers and their slack
MASK_BLOCK = 0x40                             # the eight words and their slack
FRAME = 0x130                                 # the pushes, the frame and the cookie
STACK_WINDOW = 0x20
DEST = emu.HEAP + 0x40000                     # the buffer the stack word names
LIST = emu.HEAP + 0x50000                     # the buffer ECX names
MASK = emu.HEAP + 0x60000                     # the eight words EDX names
SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
# The body bytes of the local executable: their length, and their sha256.
STOCK_LEN = 0x60B77C - FUNC
STOCK_SHA256 = "a6fa8aff7be7bd8e4b6fd9f91c19d77aac208b2a8ceb5a415776999b475e1193"
MASK_CONST = 0xFFFFFFFF
BYTE_MASK = 0xFF
CALL_LIMIT = 20000
SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000
ENTRY_ESP = SP_INIT - 8                       # the return word plus one stack word
ESP_AFTER_RET = ENTRY_ESP + 4 + 4             # RET 0x4 pops the return word and the stack word
EBP = ENTRY_ESP - 4                           # PUSH EBP at 0x60b640
SAVED_EBP = 0x12c                             # FRAME offsets of the pushed pair
SAVED_EBX = 0x14
SAVED_ESI = 0x10
SAVED_EDI = 0xc
CALL_RETURN = 0x60B778                       # the word the CALL at 0x60b773 pushes
SLOT_BASE = 0x18                              # the array base, the list, the word
SLOT_LIST = 0x1c
SLOT_DEST = 0x20
SLOT_INDEX = 0x24
SLOT_BITS = 0x28                              # the 256 bit bytes
SLOT_COOKIE = 0x128
STACK_WORD = 4                                # ENTRY_ESP + 0x4, still there
REGISTERS = ("eax", "ebx", "ecx", "edx", "esi", "edi", "ebp")


def pattern(size, seed):
    """A buffer with no zero byte in it, so a written 0 shows anywhere."""
    return bytes((((i * 7 + seed) & 0x7F) | 0x80) for i in range(size))


def dword(value):
    return struct.pack("<I", value & MASK_CONST)


def cookie_of(seed):
    """The stock cookie global for one case."""
    return (0x13B7C0DE ^ (seed * 0x9E3779B1)) & MASK_CONST


def incoming_of(seed):
    """The registers the entry sees."""
    low = seed & 0xFFFF
    return {"eax": 0x1A000000 + low, "ebx": 0x2B000000 + low,
            "ecx": 0x3C000000 + low, "edx": 0x4D000000 + low,
            "esi": 0x5E000000 + low, "edi": 0x6F000000 + low,
            "ebp": 0x7FFE0000 + low}


def bits_of(words):
    """The 256 bytes the entry lays out: bit n of the mask at index n."""
    return bytes(((words[n >> 5] >> (n & 31)) & 1) for n in range(CELLS))


def fixed_cases():
    """Seven masks: all bits set, none set, the first and the last bit, an
    alternating pattern, one word carrying bits, and five scattered bits."""
    return [(1, DEST, LIST, (MASK_CONST,) * WORDS),
            (2, DEST, LIST, (0,) * WORDS),
            (3, DEST, LIST, (1, 0, 0, 0, 0, 0, 0, 0)),
            (4, DEST, LIST, (0, 0, 0, 0, 0, 0, 0, 0x80000000)),
            (5, DEST, LIST, (0xAAAAAAAA,) * WORDS),
            (6, LIST, DEST, (0, 0, 0xF0F0F0F, 0x0F0F0F0F, 0, 0, 0, 0)),
            (7, DEST, LIST, (0x80000009, 0x10000020, 0, 0x4, 0, 0,
                             0x2000000, 0x80000001))]


def random_case(rng):
    """Two buffers, one as the destination and one as the list, and a mask of
    any density."""
    words = tuple(rng.getrandbits(32) for _ in range(WORDS))
    if rng.random() < 0.5:
        words = tuple(w if rng.random() < 0.5 else 0 for w in words)
    dest_at, list_at = rng.sample((DEST, LIST), 2)
    return (rng.getrandbits(24), dest_at, list_at, words)


def model(case, mutation=None):
    """What the entry should leave: the registers, ESP, the two stack windows,
    the frame, the destination, the list, the mask and the cookie global."""
    (seed, dest_at, list_at, words) = case
    incoming = incoming_of(seed)
    cookie = cookie_of(seed)
    registers = dict(incoming)

    bits = bits_of(words)
    if mutation == "expansion_stops_after_one_group":
        bits = bits[:4] + b"\x00" * (CELLS - 4)
    if mutation == "bit_test_ignores_position":
        bits = bytes(1 if words[n >> 5] else 0 for n in range(CELLS))

    passes = CELLS if mutation != "passes_are_255" else CELLS - 1
    count = 0
    dest = bytearray(pattern(BLOCK, seed))
    listing = bytearray(pattern(BLOCK, seed))
    for index in range(passes):
        taken = bits[index] == 0 if mutation == "zero_test_inverted" else bits[index] != 0
        if not taken:
            if mutation == "count_grows_on_every_pass":
                count += 1        # the defect: a clear bit counts too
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
            count += 1            # a taken bit counts once, as the stock does
        elif mutation != "count_not_incremented":
            count += 1
    if mutation == "slack_written":
        dest[0x104:0x108] = dword(count)

    registers["eax"] = CELLS
    # the three pushes and the saved EBP leave the entry as they came in, so
    # only EAX, ECX, EDX and EDI change; ECX ends up holding the cookie
    registers["ecx"] = cookie
    registers["edx"] = (dest_at + CELLS - 1) & MASK_CONST
    if mutation == "eax_is_the_count":
        registers["eax"] = count
    if mutation == "edx_off_by_one":
        registers["edx"] = (dest_at + CELLS - 2) & MASK_CONST
    if mutation == "ecx_is_the_index":
        registers["ecx"] = passes
    for name in ("eax", "ebx", "ecx", "edx", "esi", "edi", "ebp"):
        if mutation == name + "_clobbered":
            registers[name] = 0

    frame = bytearray(pattern(FRAME, seed))
    frame[SAVED_EDI:SAVED_EDI + 4] = dword(incoming["edi"])
    frame[SAVED_ESI:SAVED_ESI + 4] = dword(incoming["esi"])
    # the three POPs run before the CALL, so the EBX slot takes the return
    # address of 0x60b773 while the ESI and EDI slots keep the popped pair
    frame[SAVED_EBX:SAVED_EBX + 4] = dword(CALL_RETURN)
    frame[SAVED_EBP:SAVED_EBP + 4] = dword(incoming["ebp"])
    frame[SLOT_BASE:SLOT_BASE + 4] = dword(EBP - 0x105 if mutation != "base_is_the_table"
                                           else EBP - 0x104)
    frame[SLOT_LIST:SLOT_LIST + 4] = dword(list_at)
    frame[SLOT_DEST:SLOT_DEST + 4] = dword(dest_at)
    frame[SLOT_INDEX:SLOT_INDEX + 4] = dword(passes if mutation != "index_slot_is_the_bit"
                                             else CELLS - 4)
    frame[SLOT_BITS:SLOT_BITS + CELLS] = bits
    if mutation != "cookie_missing":
        frame[SLOT_COOKIE:SLOT_COOKIE + 4] = dword(cookie ^ EBP)
    if mutation == "table_overlaps_cookie":
        frame[SLOT_COOKIE:SLOT_COOKIE + 4] = dword(bits[CELLS - 1])
    if mutation == "saved_ebp_missing":
        frame[SAVED_EBP:SAVED_EBP + 4] = pattern(4, seed)
    if mutation == "call_return_missing":
        frame[SAVED_EBX:SAVED_EBX + 4] = pattern(4, seed)
    if mutation == "saved_esi_missing":
        frame[SAVED_ESI:SAVED_ESI + 4] = pattern(4, seed)
    if mutation == "saved_edi_missing":
        frame[SAVED_EDI:SAVED_EDI + 4] = pattern(4, seed)

    if mutation == "size_word_missing":
        pass
    elif mutation == "size_word_is_the_count":
        dest[0x100:0x104] = dword(count)
    else:
        dest[0x100:0x104] = dword(CELLS)
    if mutation == "count_word_missing":
        pass
    elif mutation == "count_word_is_the_size":
        listing[0x100:0x104] = dword(CELLS)
    else:
        listing[0x100:0x104] = dword(count)

    above = bytearray(pattern(STACK_WINDOW, seed))
    above[0:4] = dword(emu.RET_MAGIC)
    above[STACK_WORD:STACK_WORD + 4] = dword(dest_at)
    if mutation == "stack_word_removed":
        above[STACK_WORD:STACK_WORD + 4] = dword(0)

    mask_block = b"".join(dword(w) for w in words) + pattern(MASK_BLOCK - 32, seed)
    if mutation == "mask_written":
        mask_block = b"\x00" + mask_block[1:]
    if mutation == "cookie_global_written":
        cookie_after = dword(0)
    else:
        cookie_after = dword(cookie)

    if mutation == "esp_off_by_four":
        esp = ENTRY_ESP + 4
    else:
        esp = ESP_AFTER_RET
    return {"registers": dict((n, registers[n]) for n in REGISTERS),
            "esp": esp, "above": bytes(above), "frame": bytes(frame),
            "dest": bytes(dest), "list": bytes(listing),
            "mask": mask_block, "cookie": cookie_after}


MUTATIONS = ("expansion_stops_after_one_group", "bit_test_ignores_position",
             "passes_are_255", "zero_test_inverted", "store_dropped",
             "store_is_the_index", "list_not_written", "list_is_the_position",
             "count_not_incremented", "count_grows_on_every_pass",
             "slack_written", "size_word_missing", "size_word_is_the_count",
             "count_word_missing", "count_word_is_the_size",
             "base_is_the_table", "index_slot_is_the_bit", "cookie_missing",
             "table_overlaps_cookie", "saved_ebp_missing", "call_return_missing",
             "saved_esi_missing", "saved_edi_missing", "stack_word_removed",
             "mask_written", "cookie_global_written", "esp_off_by_four",
             "eax_is_the_count", "edx_off_by_one", "ecx_is_the_index",
             "eax_clobbered", "ebx_clobbered", "ecx_clobbered",
             "edx_clobbered", "esi_clobbered", "edi_clobbered",
             "ebp_clobbered")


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
        body = bytes(machine.read(FUNC, STOCK_LEN))
        if hashlib.sha256(body).hexdigest() != STOCK_SHA256:
            raise SystemExit(f"FUN_{FUNC:08x} does not carry the {STOCK_LEN} body "
                             f"bytes the oracle expects")
        table = bytes(machine.read(BIT_TABLE, 4 * WORDS))
        if table != b"".join(dword(1 << n) for n in range(WORDS)):
            raise SystemExit(f"0x{BIT_TABLE:x} does not hold 1 << n")

    def run(self, case):
        """(the seed, the destination, the list, the eight mask words)."""
        machine = self.machine
        mu = machine.mu
        (seed, dest_at, list_at, words) = case
        mu.mem_write(dest_at, pattern(BLOCK, seed))
        mu.mem_write(list_at, pattern(BLOCK, seed))
        mu.mem_write(MASK, b"".join(dword(w) for w in words)
                     + pattern(MASK_BLOCK - 32, seed))
        mu.mem_write(ENTRY_ESP - FRAME, pattern(FRAME, seed))
        mu.mem_write(ENTRY_ESP, pattern(STACK_WINDOW, seed))
        mu.mem_write(COOKIE, dword(cookie_of(seed)))
        registers = incoming_of(seed)
        registers.update({"ecx": list_at, "edx": MASK})      # the two register arguments
        machine.call(FUNC, dest_at, limit=CALL_LIMIT, regs=registers)
        return {"registers": dict(
                    (name, mu.reg_read(getattr(x86_const,
                                               "UC_X86_REG_" + name.upper())))
                    for name in REGISTERS),
                "esp": mu.reg_read(UC_X86_REG_ESP),
                "above": bytes(mu.mem_read(ENTRY_ESP, STACK_WINDOW)),
                "frame": bytes(mu.mem_read(ENTRY_ESP - FRAME, FRAME)),
                "dest": bytes(mu.mem_read(dest_at, BLOCK)),
                "list": bytes(mu.mem_read(list_at, BLOCK)),
                "mask": bytes(mu.mem_read(MASK, MASK_BLOCK)),
                "cookie": bytes(mu.mem_read(COOKIE, 4))}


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
                        f"bits={sum(bin(w).count('1') for w in case[3])} "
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
    parser.add_argument("--count", type=int, default=60)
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