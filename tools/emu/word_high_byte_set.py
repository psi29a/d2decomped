# SPDX-License-Identifier: GPL-3.0-or-later
"""FUN_0044be30 on game.exe 1.14d, against a model written from its disassembly.

Run: cd tools/emu && .venv/bin/python word_high_byte_set.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_0044be30

`FUN_0044be30` (`0x44be30..0x44be46`, 22 bytes) takes the record in `ECX` and a
byte in `DL`, and rewrites the word at `+0` of that record (the bytes from
`DumpBytes 0x44be30 0x44be46`, 2026-12-08):

    0044be30  PUSH ESI                       ; 56
    0044be31  MOV ESI,ECX                    ; 8b f1    the record, in ECX
    0044be33  MOV AX,word ptr [ESI]          ; 66 8b 06
    0044be36  XOR ECX,ECX                    ; 33 c9
    0044be38  MOV CH,DL                      ; 8a ea     CX = DL << 8
    0044be3a  AND AX,0xe0ff                  ; 66 25 ff e0
    0044be3e  OR AX,CX                       ; 66 0b c1
    0044be41  MOV word ptr [ESI],AX          ; 66 89 06  a word store
    0044be44  POP ESI                        ; 5e       ESI comes back as it came in
    0044be45  RET                            ; c3       no stack argument

The stored word is `(old & 0xe0ff) | (DL << 8)`: bits 8..12 are replaced by the
low five bits of `DL`, and the high byte becomes `(old_high & 0xe0) | DL`, so
bits 13..15 stay set when either the old word or `DL` sets them; the low byte of
the word keeps its value. `DL` is read from
`EDX`, which the function leaves alone, and the two 16-bit operations leave the
upper half of `EAX` as it came in, while `ECX` ends as `DL << 8`.

XrefsTo (2026-12-08) lists no call site for `FUN_0044be30`.

The observables of a case: the word at `+0` of the record, the record's whole
0x20-byte buffer (the bytes at `+2` and after keep the pattern a planted write
shows in), a second heap buffer nothing may touch, `EAX` (the entry upper half with
the stored word below it), `EBX`, `ECX` (`DL << 8`), `EDX`, `ESI`, `EDI`, `EBP`,
the 0x40-byte stack region under the entry ESP (`RET_MAGIC` and the saved `ESI`)
and `EIP == emu.RET_MAGIC`. The byte domain is small: the fixed cases enumerate
the 256 values of `DL` on one word and then the word edges (0x0000, 0x00ff,
0x0100, 0x8000, 0xe000, 0xe0ff, 0xffff) against `DL` 0x00, 0x5a and 0xff, before
the random cases.

`--mutation-check` plants one defect at a time in the model: the store
(`store_dropped`, `store_is_a_dword`, `store_at_plus_two`, `record_at_plus_four`,
`record_guard_written`, `mask_loses_low_byte`), the byte it takes (`byte_from_ecx`,
`xor_dropped`), the registers it leaves (`eax_high_half_cleared`, `esi_not_restored`,
`edx_not_kept`), the stack word (`saved_esi_missing`, `esp_off_by_four`) and the
heap sentinel (`heap_written`).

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

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x44BE30
STOCK = bytes.fromhex("568bf1668b0633c98aea6625ffe0660bc16689065ec3")
RECORD = 0x20                     # bytes of record the case fills with a pattern
SCRATCH = 0x80
MASK = 0xFFFFFFFF
WORD_MASK = 0xFFFF
KEEP = 0xE0FF                     # the AND mask at 0x44be3a
CALL_LIMIT = 100000
SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000     # where emu.Emu.call starts
ENTRY_ESP = SP_INIT - 4           # emu.call pushes RET_MAGIC, no stack argument
ESP_AFTER_RET = SP_INIT           # the plain RET over the return word
BELOW, FRAME = 0x20, 0x40        # the watched stack region under the entry ESP
OFF_RET, OFF_ESI = BELOW, BELOW - 4


def pattern(size, seed):
    """A block with no zero byte in it, so a stored 0 shows anywhere."""
    return bytes((((i * 7 + seed) & 0x7F) | 0x80) for i in range(size))


def dword(value):
    return struct.pack("<I", value & MASK)


def half(value):
    return struct.pack("<H", value & WORD_MASK)


class Rig:
    """One emulator: each case refills the record and the sentinels."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        block = self.machine.alloc(RECORD + 0x30)
        self.record = block + 0x28         # a low byte the ECX-sourced mutants see
        self.scratch = self.machine.alloc(SCRATCH)

    def run(self, case):
        """(word, edx, eax, ebx, esi, edi, ebp, seed): fill the record and the
        sentinels, call FUN_0044be30 with the record in ECX and the byte in DL,
        and return what it did.  DL is the low byte of EDX."""
        word, edx_in, eax_in, ebx_in, esi_in, edi_in, ebp_in, seed = case
        machine = self.machine
        mu = machine.mu
        image = bytearray(pattern(RECORD, seed & 0x7F))
        image[0:2] = half(word)
        machine.mu.mem_write(self.record, bytes(image))
        machine.mu.mem_write(self.scratch, pattern(SCRATCH, (seed + 1) & 0x7F))
        machine.mu.mem_write(ENTRY_ESP - BELOW, pattern(FRAME, (seed + 2) & 0x7F))
        machine.call(FUNC, ecx=self.record, edx=edx_in,
                     regs={"eax": eax_in, "ebx": ebx_in, "esi": esi_in,
                           "edi": edi_in, "ebp": ebp_in}, limit=CALL_LIMIT)
        return {
            "word": machine.r16(self.record),
            "record": bytes(machine.read(self.record, RECORD)),
            "scratch": bytes(machine.read(self.scratch, SCRATCH)),
            "frame": bytes(machine.read(ENTRY_ESP - BELOW, FRAME)),
            "eax": mu.reg_read(UC_X86_REG_EAX),
            "ebx": mu.reg_read(UC_X86_REG_EBX),
            "ecx": mu.reg_read(UC_X86_REG_ECX),
            "edx": mu.reg_read(UC_X86_REG_EDX),
            "esi": mu.reg_read(UC_X86_REG_ESI),
            "edi": mu.reg_read(UC_X86_REG_EDI),
            "ebp": mu.reg_read(UC_X86_REG_EBP),
            "esp": mu.reg_read(UC_X86_REG_ESP),
            "eip": mu.reg_read(UC_X86_REG_EIP),
        }


def fixed_cases():
    """(word, edx, eax, ebx, esi, edi, ebp, seed): the 256 values of DL (the low
    byte of EDX) on one word, then the word edges against three bytes."""
    cases = [(0x1234, 0x50000000 | dl, 0xABCD0000 + dl, 0x20000000 + dl,
              0x60000000 + dl, 0x70000000 + dl, 0x7FFE0000 + dl, dl)
             for dl in range(0x100)]
    words = (0x0000, 0x00FF, 0x0100, 0x8000, 0xE000, 0xE0FF, 0xFFFF)
    edges = [(word, dl) for word in words for dl in (0x00, 0x5A, 0xFF)]
    cases += [(word, 0x50000000 | dl, 0xABCD1234, 0x20000000, 0x60000000,
               0x70000000, 0x7FFE1234, 0x40 + index)
              for index, (word, dl) in enumerate(edges)]
    return cases


def random_case(rng):
    """A word from the range and a byte from it, with the entry registers of their
    own; the upper half of EAX differs from the stored word most of the time."""
    return (rng.getrandbits(16), rng.getrandbits(32),
            rng.choice([rng.getrandbits(32) & 0xFFFF0000, rng.getrandbits(32)]),
            rng.getrandbits(32), rng.getrandbits(32), rng.getrandbits(32),
            rng.choice([0x7FFE1234, rng.getrandbits(32)]), rng.getrandbits(8))


def record_image(word, seed, stores):
    """The record as the call should leave it: the pattern with the word the case
    put at +0, then each (offset, value, size) the model claims was stored."""
    data = bytearray(pattern(RECORD, seed & 0x7F))
    data[0:2] = half(word)
    for offset, value, size in stores:
        data[offset:offset + size] = half(value) if size == 2 else dword(value)
    return bytes(data[:RECORD])


def frame_image(esi_in, seed, drop=()):
    """The stack region as the call should leave it: the pattern before the call
    with RET_MAGIC at the entry word and the saved ESI under it."""
    data = bytearray(pattern(FRAME, (seed + 2) & 0x7F))
    writes = [(OFF_RET, emu.RET_MAGIC), (OFF_ESI, esi_in)]
    for offset, value in writes:
        if offset not in drop:
            data[offset:offset + 4] = dword(value)
    return bytes(data)


def model(case, record, mutation=None):
    """What FUN_0044be30 should do, from the disassembly and the case inputs only."""
    word, edx_in, eax_in, ebx_in, esi_in, edi_in, ebp_in, seed = case
    dl = edx_in & 0xFF                       # MOV CH,DL at 0x44be38
    result = (word & KEEP) | (dl << 8)
    stores, at = [(0, result, 2)], 0
    if mutation == "store_dropped":
        stores = []
    elif mutation == "mask_loses_low_byte":
        stores = [(0, dl << 8, 2)]
    elif mutation == "byte_from_ecx":
        stores = [(0, (word & KEEP) | ((record & 0xFF) << 8), 2)]
    elif mutation == "xor_dropped":
        stores = [(0, result | (record & 0xFF), 2)]
    elif mutation == "store_at_plus_two":
        at = 2
    elif mutation == "record_at_plus_four":
        at = 4
    elif mutation == "store_is_a_dword":
        stores = [(0, (eax_in & 0xFFFF0000) | result, 4)]   # a 32-bit store takes +2 too
    stores = [(at, value, size) for _, value, size in stores]
    if mutation == "record_guard_written":
        stores = stores + [(0x10, MASK, 4)]
    image = record_image(word, seed, stores)
    eax = (eax_in & 0xFFFF0000) | result
    if mutation == "eax_high_half_cleared":
        eax = result
    frame = frame_image(esi_in, seed)
    if mutation == "saved_esi_missing":
        frame = frame_image(esi_in, seed, drop=(OFF_ESI,))
    scratch = pattern(SCRATCH, (seed + 1) & 0x7F)
    if mutation == "heap_written":
        scratch = scratch[:8] + b"\x00" + scratch[9:]
    return {
        "word": int.from_bytes(image[0:2], "little"),
        "record": image,
        "scratch": scratch,
        "frame": frame,
        "eax": eax,
        "ebx": ebx_in,
        "ecx": (dl << 8) | (record & 0xFF) if mutation == "xor_dropped" else dl << 8,
        "edx": 0x1234 if mutation == "edx_not_kept" else edx_in,
        "esi": 0x70CD60 if mutation == "esi_not_restored" else esi_in,
        "edi": edi_in,
        "ebp": ebp_in,
        "esp": ESP_AFTER_RET - 4 if mutation == "esp_off_by_four" else ESP_AFTER_RET,
    }


OBSERVABLES = ("word", "record", "scratch", "frame", "eax", "ebx", "ecx", "edx",
               "esi", "edi", "ebp", "esp")

MUTATIONS = ("store_dropped", "mask_loses_low_byte", "byte_from_ecx", "xor_dropped",
             "store_at_plus_two", "record_at_plus_four", "store_is_a_dword",
             "record_guard_written", "eax_high_half_cleared", "esi_not_restored",
             "edx_not_kept", "saved_esi_missing", "esp_off_by_four", "heap_written")


def describe(key, got, want):
    """A short line naming the first difference of an observable."""
    if key in ("record", "scratch", "frame"):
        for i in range(min(len(got), len(want))):
            if got[i] != want[i]:
                return (f"first difference at +0x{i:x}: got=0x{got[i]:02x} "
                        f"want=0x{want[i]:02x} (length {len(got)}/{len(want)})")
        return f"length got={len(got)} want={len(want)}"
    if isinstance(got, int) and isinstance(want, int):
        return f"got=0x{got:08x} want=0x{want:08x}"
    return f"got={got!r} want={want!r}"


def check(rig, seed, count, mutation=None):
    """Run the fixed cases then random ones; return a message on the first
    difference between the run and the model, else None."""
    rng = random.Random(seed)
    cases = fixed_cases()
    cases.extend(random_case(rng) for _ in range(max(0, count - len(cases))))
    for number, case in enumerate(cases):
        got = rig.run(case)
        want = model(case, rig.record, mutation)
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
    parser.add_argument("--count", type=int, default=1000)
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
    rig = Rig(str(exe))
    if bytes(rig.machine.read(FUNC, len(STOCK))) != STOCK:
        raise SystemExit(f"FUN_{FUNC:08x} is not the {len(STOCK)} bytes the oracle rebuilds")
    difference = check(rig, args.seed, args.count)
    if difference:
        raise SystemExit(f"FAIL {difference}")
    fixed = len(fixed_cases())
    print(f"ok: {max(args.count, fixed)} cases for FUN_{FUNC:08x} word_high_byte_set "
          f"({fixed} of them fixed)")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(rig, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught FUN_{FUNC:08x}.{mutation}: {caught[:140]}")


if __name__ == "__main__":
    main()
