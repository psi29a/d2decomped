# SPDX-License-Identifier: GPL-3.0-or-later
"""FUN_00425e80 on game.exe 1.14d, against a model written from its disassembly.

Run: cd tools/emu && .venv/bin/python store_be64.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_00425e80

`FUN_00425e80` writes the eight bytes of a 64-bit value, most significant byte
first, at the pointer in `ECX`: two stack dwords, `RET 8`
(`0x425e80..0x425ed4`, 85 bytes), a leaf with no call, import or FPU.

    PUSH EBP ; MOV EBP,ESP
    MOV EDX,[EBP + 0x8] ; MOV EAX,[EBP + 0xc]           ; EDX = low dword, EAX = high dword
    MOV byte ptr [ECX + 0x7],DL
    SHRD EDX,EAX,0x8 ; SHR EAX,0x8                      ; (EDX:EAX) >>= 8, seven pairs
    MOV byte ptr [ECX + 0x6],DL
    ... (the same pair, then the byte, down to) ...
    MOV byte ptr [ECX + 0x1],DL
    SHRD EDX,EAX,0x8 ; SHR EAX,0x8
    MOV byte ptr [ECX],DL
    POP EBP ; RET 0x8

With `V = (high << 32) | low`, each `SHRD EDX,EAX,8` plus `SHR EAX,8` moves the
pair `V >> 8k` into `EDX:EAX`, so store number k (k = 0 for the first store) writes
`(V >> (8 * k)) & 0xff` at `ECX + (7 - k)`: the first store puts the least
significant byte at `[ECX + 7]` and the last the most significant at `[ECX]`. Seven pairs run, so on return `EAX`
is 0 (`V >> 64`) and `EDX` is `V >> 56`, the most significant byte. `ECX` itself
is only read as the base, `EBX`/`ESI`/`EDI` are not touched and only `EBP` is
saved. XrefsTo: 0 callers (2026-12-05), so nothing in the image shows a caller;
it sits between `sha1_init` (`FUN_00425d90`) and `sha1_final` (`FUN_00425f00`) in
address order, which the disassembly does not connect to it.

The observables of a case are the eight stored bytes together with the rest of
the watched block (the block is a pattern with no zero byte, so a stored 0, a
byte written one slot off or a byte past the eight all show), `EAX`, `EDX`,
`ECX`, `ESP`, `EBP` and the untouched `EBX`/`ESI`/`EDI`. The fixed cases pair
the interesting dwords (0, 1, 0xff, 0x100, 0x000000ff, 0xff000000, 0x7fffffff,
0x80000000, 0xffffffff) with each of the eight pointer alignments and with a
non-zero incoming `EDX`, so a byte order or a one-slot shift cannot pass.
`--mutation-check` plants one defect at a time in the model.

`d2d` has no counterpart of this function.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import (UC_X86_REG_EAX, UC_X86_REG_EBX, UC_X86_REG_ECX,
                               UC_X86_REG_EDX,
                               UC_X86_REG_EBP, UC_X86_REG_EDI, UC_X86_REG_EIP,
                               UC_X86_REG_ESI, UC_X86_REG_ESP)

import emu

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x425E80
M64 = (1 << 64) - 1
BLOCK = 0x40
GUARD = 0x40                      # bytes behind the block that nothing may touch
CALL_LIMIT = 100000
SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000     # where emu.Emu.call starts
MASK = 0xFFFFFFFF


def pattern(size, seed):
    """A block with no zero byte in it, so a stored 0 shows anywhere."""
    return bytes((((i * 7 + seed) & 0x7F) | 0x80) for i in range(size))

class Rig:
    """One emulator; each case refills the watched block and calls the leaf."""

    def __init__(self, exe, seed):
        self.machine = emu.Emu(exe)
        self.blocks = [self.machine.alloc(BLOCK + GUARD) for _ in range(2)]

    def run(self, block, offset, low, high, entry_edx, entry_eax, entry_ebx,
            entry_esi, entry_edi, entry_ebp, seed):
        """Call FUN_00425e80; return what it stored and left behind."""
        machine = self.machine
        mu = machine.mu
        ptr = block + offset
        mu.mem_write(block, pattern(BLOCK + GUARD, seed & 0x7F))
        machine.call(FUNC, low, high, ecx=ptr, edx=entry_edx, limit=CALL_LIMIT,
                     regs={"eax": entry_eax, "ebx": entry_ebx, "esi": entry_esi,
                           "edi": entry_edi, "ebp": entry_ebp})
        return {
            "bytes": bytes(machine.read(block, BLOCK + GUARD)),
            "eax": mu.reg_read(UC_X86_REG_EAX),
            "edx": mu.reg_read(UC_X86_REG_EDX),
            "ecx": mu.reg_read(UC_X86_REG_ECX),
            "eip": mu.reg_read(UC_X86_REG_EIP),
            "esp": mu.reg_read(UC_X86_REG_ESP),
            "ebp": mu.reg_read(UC_X86_REG_EBP),
            "kept": (mu.reg_read(UC_X86_REG_EBX), mu.reg_read(UC_X86_REG_ESI),
                     mu.reg_read(UC_X86_REG_EDI)),
        }


WORDS = (0, 1, 0xFF, 0x100, 0x000000FF, 0xFF000000, 0x7FFFFFFF, 0x80000000,
         0xFFFFFFFF)


def fixed_cases(rig):
    """(block, offset, low, high, entry_edx, eax, ebx, esi, edi, ebp, seed): the
    interesting dwords paired with each pointer alignment, and non-zero incoming
    registers (EDX is overwritten by the function, the others must survive)."""
    a, b = rig.blocks
    cases = []
    for index, low in enumerate(WORDS):
        for high in WORDS:
            cases.append((a if index % 2 else b, index % 8, low, high,
                          0x11111111 + index, index, 0x2222, 0x3333, 0x4444,
                          0x5555, index))
    cases += [
        (a, 0, 0, 0, 0xFFFFFFFF, 0, 0, 0, 0, 0, 100),        # V = 0: eight zero bytes
        (a, 7, 0xFFFFFFFF, 0xFFFFFFFF, 0, 0xDEAD, 0xBEEF, 0xCAFE, 0xF00D, 1, 101),
        (b, 1, 0x80000000, 0x00000001, 1, 0, 1, 0, 0x7FFFFFFF, 2, 102),
        (b, 3, 0x000000FF, 0xFF000000, 0xFF, 2, 0, 3, 0, 3, 103),
        (a, 4, 0x01020304, 0x05060708, 0x0A0B0C0D, 4, 5, 6, 7, 8, 104),
    ]
    return cases


def random_case(rng, rig):
    return (rng.choice(rig.blocks), rng.randrange(0, 8),
            rng.choice([0, 1, 0xFF, 0x100, rng.getrandbits(32), MASK,
                        0x80000000, 0x7FFFFFFF]),
            rng.choice([0, 1, 0xFF, 0x100, rng.getrandbits(32), MASK,
                        0x80000000, 0x7FFFFFFF]),
            rng.getrandbits(32), rng.getrandbits(32), rng.getrandbits(32),
            rng.getrandbits(32), rng.getrandbits(32), rng.getrandbits(32),
            rng.getrandbits(8))


def be64(value):
    """The eight bytes of value, most significant byte first."""
    return [(value >> (8 * (7 - slot))) & 0xFF for slot in range(8)]


def model(case, mutation=None):
    """What FUN_00425e80 should do, from the disassembly only."""
    (block, offset, low, high, entry_edx, entry_eax, entry_ebx, entry_esi,
     entry_edi, entry_ebp, seed) = case
    value = ((high << 32) | low) & M64
    digits = be64(value)
    if mutation == "bytes_little_endian":
        digits = [(value >> (8 * slot)) & 0xFF for slot in range(8)]
    elif mutation == "halves_swapped":
        digits = be64(((low << 32) | high) & M64)
    elif mutation == "shift_step_one":
        digits = [((value >> (8 * (7 - slot))) >> 8) & 0xFF for slot in range(8)]
    elif mutation == "dword_bytes_reversed":
        base = be64(value)
        digits = base[3::-1] + base[7:3:-1]
    elif mutation == "low_from_entry_edx":
        digits = be64(((high << 32) | entry_edx) & M64)
    elif mutation == "high_from_entry_eax":
        digits = be64(((entry_eax << 32) | low) & M64)
    data = bytearray(pattern(BLOCK + GUARD, seed & 0x7F))
    start = offset + (1 if mutation == "store_offset_plus_one" else 0)
    for slot, digit in enumerate(digits):
        if mutation == "first_byte_kept" and slot == 0:
            continue                                # bug: the top byte is not stored
        if mutation == "last_byte_kept" and slot == 7:
            continue                                # bug: the least byte is not stored
        if mutation == "low_half_zeroed" and slot >= 4:
            continue                                # bug: the low dword is skipped
        data[start + slot] = digit
    if mutation == "guard_zeroed":
        data[offset + 8:] = b"\0" * (len(data) - offset - 8)
    elif mutation == "block_zeroed":
        data[:] = b"\0" * len(data)
    eax = 0                                         # EAX = V >> 64 after seven pairs
    if mutation == "eax_is_value_top":
        eax = (value >> 56) & MASK
    elif mutation == "eax_is_low":
        eax = low
    edx = (value >> 56) & MASK                      # EDX = V >> 56, the top byte
    if mutation == "edx_zero":
        edx = 0
    elif mutation == "edx_is_high":
        edx = high
    ecx = block + offset
    if mutation == "ecx_clobbered":
        ecx = (ecx + 4) & MASK
    ebp = 0 if mutation == "ebp_not_restored" else entry_ebp
    kept = (entry_ebx, entry_esi, entry_edi)
    if mutation == "ebx_not_kept":
        kept = (0, entry_esi, entry_edi)
    elif mutation == "esi_not_kept":
        kept = (entry_ebx, 0, entry_edi)
    elif mutation == "edi_not_kept":
        kept = (entry_ebx, entry_esi, 0)
    return {
        "bytes": bytes(data),
        "eax": eax,
        "edx": edx,
        "ecx": ecx,
        "esp": SP_INIT - (4 if mutation == "frame_not_popped" else 0),
        "ebp": ebp,
        "kept": kept,
    }


MUTATIONS = ("bytes_little_endian", "halves_swapped", "shift_step_one",
             "dword_bytes_reversed", "low_from_entry_edx", "high_from_entry_eax",
             "store_offset_plus_one", "first_byte_kept", "last_byte_kept",
             "low_half_zeroed", "guard_zeroed", "block_zeroed", "eax_is_value_top",
             "eax_is_low", "edx_zero", "edx_is_high", "ecx_clobbered",
             "ebp_not_restored", "frame_not_popped", "ebx_not_kept",
             "esi_not_kept", "edi_not_kept")

OBSERVABLES = ("bytes", "eax", "edx", "ecx", "esp", "ebp", "kept")


def describe(key, got, want):
    if key == "bytes":
        for i in range(min(len(got), len(want))):
            if got[i] != want[i]:
                return (f"first difference at +0x{i:x}: got=0x{got[i]:02x} "
                        f"want=0x{want[i]:02x} (length {len(got)}/{len(want)})")
        return f"length got={len(got)} want={len(want)}"
    return f"got={got!r} want={want!r}"


def check(rig, seed, count, mutation=None):
    """Run the fixed cases then random ones; return a message on the first
    difference between the run and the model, else None."""
    rng = random.Random(seed)
    cases = fixed_cases(rig)
    while len(cases) < count:
        cases.append(random_case(rng, rig))
    rig.cases_run = len(cases)                      # what the ok line reports
    for number, case in enumerate(cases):
        got = rig.run(*case)
        want = model(case, mutation)
        for key in OBSERVABLES:
            if got[key] != want[key]:
                return (f"case {number} FUN_{FUNC:08x} inputs={case!r} {key}: "
                        f"{describe(key, got[key], want[key])}")
        if got["eip"] != emu.RET_MAGIC:
            return f"case {number} FUN_{FUNC:08x} did not return: eip={got['eip']:08x}"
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
    rig = Rig(str(exe), args.seed)
    difference = check(rig, args.seed, args.count)
    if difference:
        raise SystemExit(f"FAIL {difference}")
    print(f"ok: {rig.cases_run} cases for FUN_{FUNC:08x} store_be64")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(rig, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught FUN_{FUNC:08x}.{mutation}: {caught[:140]}")


if __name__ == "__main__":
    main()
