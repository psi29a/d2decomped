# SPDX-License-Identifier: GPL-3.0-or-later
"""FUN_00426010 on game.exe 1.14d, against a model written from its disassembly.

Run: cd tools/emu && .venv/bin/python sbig_export_zero_filled.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_00426010

`FUN_00426010` exports a number into a buffer and clears the part of the
requested capacity the export did not use (`0x426010..0x426042`, 51 bytes,
`RET 8`, a pointer in `ECX`):

    PUSH EBP ; MOV EBP,ESP
    MOV ECX,[ECX]                        ; ECX = *ECX, the number
    PUSH ESI ; MOV ESI,[EBP + 0xc]       ; ESI = the second stack word (capacity)
    PUSH EDI ; MOV EDI,[EBP + 0x8]       ; EDI = the first stack word (destination)
    LEA EAX,[EBP + 0xc]
    PUSH EAX ; PUSH ESI ; PUSH EDI ; PUSH ECX
    CALL 0x00423b30                      ; (number, destination, capacity, &capacity)
    MOV EAX,[EBP + 0xc]                  ; the count the callee left there
    CMP EAX,ESI ; JNC done               ; unsigned: count >= capacity clears nothing
    SUB ESI,EAX                          ; capacity - count
    PUSH ESI ; ADD EAX,EDI ; PUSH EAX
    CALL 0x0041d300                      ; (destination + count, capacity - count)
    done: MOV EAX,EDI ; POP EDI ; POP ESI ; POP EBP ; RET 0x8

So the four arguments the export callee `FUN_00423b30` (the SBigToBinaryBuffer
of source-module.md, `RET 0x10`) receives are the dereferenced `ECX`, the first
stack word, the second stack word and the address of that second word, and the
clearing callee `FUN_0041d300` (the two-dword memset wrapper of
source-module.md, `RET 8`) receives the destination advanced by the count the
callee stored, over `capacity - count` bytes. The count is read back from the
stack slot after the call, so the callee's own answer is not used; the
destination comes back in `EAX`. `ECX` keeps whatever the last callee leaves.
XrefsTo: 0 callers (2026-12-05).

Both callees are hooked (`machine.hook`, 4 and 2 stack words): the export hook
stands in for the real one by writing `min(count, capacity)` bytes of a
per-case byte at the destination, storing the per-case `count` at the pointer it
received and leaving `ECX` a per-case value; the clearing hook records its two
arguments, fills the part of the destination block its count covers and leaves
`ECX` a per-case value. Those two `ECX` values are observables: which one is in
`ECX` at the `ret` says whether the clearing arm ran.

The observables of a case are the whole destination block with its guard, the
count slot the callee wrote, the words above the caller's frame, `EAX`, `ESP`,
`EBP`, `ECX` and the saved `EBX`/`ESI`/`EDI`, plus the first argument the export hook saw (the number the
slot holds, not the slot's address) and the arguments the clearing hook saw. The fixed cases pair capacities (0, 1, 2, 3, 0x3f, 0x40) with counts
below, equal and above them, including 0x7fffffff, 0x80000000 and 0xffffffff so
the unsigned `CMP` cannot pass for a signed one, with each of the eight pointer
alignments; `--mutation-check` plants one defect at a time in the model.

`d2d` has no counterpart of this function.
"""
import argparse
import hashlib
import os
import random
import struct
from pathlib import Path

from unicorn.x86_const import (UC_X86_REG_EAX, UC_X86_REG_EBX, UC_X86_REG_ECX,
                               UC_X86_REG_EBP, UC_X86_REG_EDI, UC_X86_REG_EIP,
                               UC_X86_REG_ESI, UC_X86_REG_ESP)

import emu

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x426010
EXPORT = 0x423B30            # (number, destination, capacity, &capacity), RET 0x10
CLEAR = 0x41D300             # (destination, count), RET 8
M32 = 0xFFFFFFFF
BLOCK = 0x100                      # the watched destination block
GUARD = 0x40                       # bytes behind it that nothing may touch
CALL_LIMIT = 100000
SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000     # where emu.Emu.call starts
# emu.call pushes RET_MAGIC plus the two stack words, so it enters at SP_INIT-12.
ENTRY_ESP = SP_INIT - 12
COUNT_SLOT = SP_INIT - 4           # the second stack word, the callee's fourth argument
ESP_AFTER_RET = SP_INIT            # RET 0x8 over the two stack words
ESI_IN, EDI_IN, EBP_IN = 0x33333333, 0x44444444, 0x55555555
SENTINEL = 0x5A5A5A5A
ABOVE = struct.pack('<%dI' % (0x40 // 4), *([SENTINEL] * (0x40 // 4)))
MASK = 0xFFFFFFFF


def pattern(size, seed):
    """A block with no zero byte in it, so a stored 0 shows anywhere."""
    return bytes((((i * 7 + seed) & 0x7F) | 0x80) for i in range(size))

class Rig:
    """One emulator; each case refills the block, the count slot and the frame."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        self.block = self.machine.alloc(BLOCK + GUARD)
        self.slot = self.machine.alloc(8)
        self.machine.hook(EXPORT, self.on_export, 4)
        self.machine.hook(CLEAR, self.on_clear, 2)
        self.clear_args = None
        self.export_number = None

    def on_export(self, e):
        """Stand in for the export callee: it stores its count at the fourth
        argument and copies min(count, capacity) bytes at the second."""
        self.export_number = e.arg(0)              # the dereferenced ECX, not the slot
        count = min(self.count, e.arg(2))
        self.write(e.arg(1), count, self.byte_a)
        e.w32(e.arg(3), self.count)
        e.mu.reg_write(UC_X86_REG_ECX, self.ecx_a)
        return self.ecx_a

    def on_clear(self, e):
        """Stand in for the clearing callee: record its two arguments and fill
        the bytes of the block its count covers."""
        self.clear_args = (e.arg(0), e.arg(1))
        self.write(e.arg(0), e.arg(1), self.byte_b)
        e.mu.reg_write(UC_X86_REG_ECX, self.ecx_b)
        return self.ecx_b

    def write(self, dst, count, byte):
        """The callee's bytes: min(count, the end of the block), and nothing
        when dst is outside the watched block (a wild argument writes nowhere)."""
        if not self.block <= dst < self.block + BLOCK:
            return
        n = min(count, self.block + BLOCK - dst)
        if n > 0:
            self.machine.mu.mem_write(dst, bytes([byte]) * n)

    def run(self, case):
        """(block, dst_off, capacity, count, handle, ecx_a, ecx_b, byte_a,
        byte_b, ebx, seed): call FUN_00426010 and return what it did and left
        behind."""
        (block, dst_off, capacity, count, handle, ecx_a, ecx_b, byte_a, byte_b,
         ebx, seed) = case
        machine = self.machine
        mu = machine.mu
        self.count, self.ecx_a, self.ecx_b = count, ecx_a, ecx_b
        self.byte_a, self.byte_b = byte_a, byte_b
        self.clear_args = None
        self.export_number = None
        machine.mu.mem_write(self.block, pattern(BLOCK + GUARD, seed & 0x7F))
        machine.w32(self.slot, handle)
        for offset in range(0, 0x40, 4):           # the caller's words above the frame
            machine.w32(SP_INIT + offset, SENTINEL)
        machine.call(FUNC, self.block + dst_off, capacity, ecx=self.slot,
                     limit=CALL_LIMIT,
                     regs={"ebx": ebx, "esi": ESI_IN, "edi": EDI_IN, "ebp": EBP_IN})
        return {
            "image": bytes(machine.read(self.block, BLOCK + GUARD)),
            "count_slot": machine.r32(COUNT_SLOT),
            "above": bytes(machine.read(SP_INIT, 0x40)),
            "clear_args": self.clear_args,
            "export_number": self.export_number,
            "eax": mu.reg_read(UC_X86_REG_EAX),
            "ecx": mu.reg_read(UC_X86_REG_ECX),
            "esp": mu.reg_read(UC_X86_REG_ESP),
            "ebp": mu.reg_read(UC_X86_REG_EBP),
            "kept": (mu.reg_read(UC_X86_REG_EBX), mu.reg_read(UC_X86_REG_ESI),
                     mu.reg_read(UC_X86_REG_EDI)),
            "eip": mu.reg_read(UC_X86_REG_EIP),
        }


CAPACITIES = (0, 1, 2, 3, 0x3F, 0x40)
COUNTS = (0, 1, 0x3E, 0x3F, 0x40, 0x7FFFFFFF, 0x80000000, 0xFFFFFFFF)


def fixed_cases(rig):
    """(block, dst_off, capacity, count, handle, ecx_a, ecx_b, byte_a, byte_b,
    ebx, seed): each capacity against the counts below, at and above it (the
    unsigned CMP's own bound), with each of the eight pointer alignments and
    registers that cannot be confused with the handle or with each other."""
    cases = []
    for index, capacity in enumerate(CAPACITIES):
        for count in COUNTS:
            cases.append((rig.block, index % 8, capacity, count,
                          0x1000 + index, 0x2000 + index, 0x3000 + index,
                          (index + 1) & 0xFF, (index + 0x81) & 0xFF,
                          0x4000 + index, index))
    cases += [
        (rig.block, 0, 1, 0, 0x9000, 0xA000, 0xB000, 0x01, 0xFE, 0xC000, 200),
        (rig.block, 7, 0x40, 0x3F, 0x9001, 0xA001, 0xB001, 0x7F, 0x80, 0xC001, 201),
        (rig.block, 3, 0x40, 0x40, 0x9002, 0xA002, 0xB002, 0x00, 0xFF, 0xC002, 202),
        (rig.block, 4, 0, 0, 0x9003, 0xA003, 0xB003, 0x0F, 0xF0, 0xC003, 203),
        (rig.block, 5, 0x40, 0x80000000, 0x9004, 0xA004, 0xB004, 0x5A, 0xA5,
         0xC004, 204),
        (rig.block, 6, 2, 1, 0x9005, 0xA005, 0xB005, 0x2B, 0xD4, 0xC005, 205),
    ]
    return cases


def random_case(rng, rig):
    capacity = rng.choice([0] + list(range(1, 0x41)))
    byte_a = rng.randrange(0x100)
    return (rig.block, rng.randrange(0, 8), capacity,
            rng.choice([capacity - 1 if capacity else 0, capacity, capacity + 1,
                        0, 1, 0x7FFFFFFF, 0x80000000, 0xFFFFFFFF,
                        rng.randint(0, 0x41), rng.getrandbits(32)]),
            rng.getrandbits(32), rng.getrandbits(32), rng.getrandbits(32),
            byte_a, (byte_a + 1 + rng.randrange(0xFF)) & 0xFF,
            rng.getrandbits(32), rng.getrandbits(8))


def model(case, mutation=None):
    """What FUN_00426010 should do, from the disassembly and the case only."""
    (block, dst_off, capacity, count, handle, ecx_a, ecx_b, byte_a, byte_b,
     ebx, seed) = case
    dst = block + dst_off
    if mutation == "export_args_swapped":
        dst = block + dst_off + 4                   # bug: a wrong destination
    copied = 0 if mutation == "export_not_called" else min(count, capacity)
    if mutation == "export_count_unclamped":
        copied = count                            # bug: the capacity does not clamp it
    data = bytearray(pattern(BLOCK + GUARD, seed & 0x7F))
    start = dst + (1 if mutation == "export_offset_plus_one" else 0)
    byte = byte_b if mutation == "export_bytes_are_clear_byte" else byte_a
    for slot in covered(block, start, copied):
        data[slot] = byte
    clears = count < capacity                       # CMP EAX,ESI / JNC: unsigned
    if mutation == "arm_inverted":
        clears = count >= capacity
    elif mutation == "arm_signed":
        clears = (count ^ 0x80000000) < (capacity ^ 0x80000000)
    elif mutation == "arm_never":
        clears = False
    clear_at = dst + count
    clear_count = capacity - count
    if mutation == "clear_not_called":
        clears = False
    elif mutation == "clear_count_is_capacity":
        clear_count = capacity
    elif mutation == "clear_count_plus_one":
        clear_count = (clear_count + 1) & MASK
    elif mutation == "clear_offset_is_dst":
        clear_at = dst
    elif mutation == "clear_offset_plus_four":
        clear_at = dst + count + 4
    if clears:
        byte = byte_a if mutation == "clear_bytes_are_export_byte" else byte_b
        for slot in covered(block, clear_at, clear_count):
            data[slot] = byte
    slot_value = count
    if mutation == "count_slot_is_capacity":
        slot_value = capacity
    elif mutation == "count_slot_is_zero":
        slot_value = 0
    above = b"\0" * 0x40 if mutation == "caller_words_clobbered" else ABOVE
    eax = dst
    if mutation == "return_zero":
        eax = 0
    elif mutation == "return_capacity":
        eax = capacity
    elif mutation == "return_count":
        eax = count
    ecx = ecx_b if clears else ecx_a
    if mutation == "ecx_is_handle":
        ecx = handle
    elif mutation == "ecx_is_export_value":
        ecx = ecx_a
    ebp = 0 if mutation == "ebp_not_restored" else EBP_IN
    kept = (ebx, ESI_IN, EDI_IN)
    if mutation == "ebx_not_kept":
        kept = (0, ESI_IN, EDI_IN)
    elif mutation == "esi_not_kept":
        kept = (ebx, 0, EDI_IN)
    elif mutation == "edi_not_kept":
        kept = (ebx, ESI_IN, 0)
    esp = ESP_AFTER_RET
    if mutation == "frame_not_popped":
        esp = ENTRY_ESP
    elif mutation == "extra_word_popped":
        esp = ESP_AFTER_RET + 4
    return {
        "image": bytes(data),
        "count_slot": slot_value,
        "above": above,
        "clear_args": (clear_at, clear_count) if clears else None,
        "export_number": 0 if mutation == "export_number_is_zero" else handle,
        "eax": eax,
        "ecx": ecx,
        "esp": esp,
        "ebp": ebp,
        "kept": kept,
    }


def covered(base, dst, count):
    """The block offsets a hooked callee writes: min(count, the end of the
    block), and none when dst is outside the block."""
    if not base <= dst < base + BLOCK or count <= 0:
        return ()
    return range(dst - base, dst - base + min(count, base + BLOCK - dst))


MUTATIONS = ("export_number_is_zero", "export_args_swapped", "export_not_called",
             "export_count_unclamped", "export_offset_plus_one",
             "export_bytes_are_clear_byte", "arm_inverted", "arm_signed",
             "arm_never", "clear_not_called", "clear_count_is_capacity",
             "clear_count_plus_one", "clear_offset_is_dst",
             "clear_offset_plus_four", "clear_bytes_are_export_byte",
             "count_slot_is_capacity", "count_slot_is_zero",
             "caller_words_clobbered", "return_zero", "return_capacity",
             "return_count", "ecx_is_handle", "ecx_is_export_value",
             "ebp_not_restored", "frame_not_popped", "extra_word_popped",
             "ebx_not_kept", "esi_not_kept", "edi_not_kept")

OBSERVABLES = ("image", "count_slot", "above", "clear_args", "export_number", "eax", "ecx",
               "esp", "ebp", "kept")


def describe(key, got, want):
    if key == "image":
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
        got = rig.run(case)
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
    rig = Rig(str(exe))
    difference = check(rig, args.seed, args.count)
    if difference:
        raise SystemExit(f"FAIL {difference}")
    print(f"ok: {rig.cases_run} cases for FUN_{FUNC:08x} sbig_export_zero_filled")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(rig, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught FUN_{FUNC:08x}.{mutation}: {caught[:140]}")


if __name__ == "__main__":
    main()
