# SPDX-License-Identifier: GPL-3.0-or-later
"""FUN_00410B50 on game.exe 1.14d, against a model written from its disassembly.

Run: cd tools/emu && .venv/bin/python bits_clear.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_00410B50

`FUN_00410B50` is the single-bit clear at `0x410b50`: 32 bytes, a leaf (no call
and no import), and the twin of `bits_set` (`0x410b10`, whose oracle is
`bits_set.py`) with AND over the complement table instead of OR over the mask
table:

    PUSH EBP; MOV EBP,ESP
    MOV EAX,[EBP+0xc]; MOV EDX,[EBP+0x8]; MOV ECX,EAX; SAR ECX,3; AND EAX,7
    MOV AL,byte ptr [EAX*4 + 0x6ce2e8]; ADD ECX,EDX; AND byte ptr [ECX],AL
    POP EBP; RET 0x8

Two stack arguments: the byte address and the index. `SAR ECX,3` splits the index
into the signed byte offset `index >> 3` and `AND EAX,7` into the bit; the mask
comes from the dword table at `0x6ce2e8`, whose low bytes are the complements
0xFE, 0xFD, 0xFB, 0xF7, 0xEF, 0xDF, 0xBF and 0x7F (read out of the mapped exe by
this script's own constants), and is ANDed into the byte `address + (index >> 3)`.
EAX at the `ret` is that mask byte, and `ret 8` drops the two arguments.

XrefsTo of 2026-12-21 lists seven call sites in five functions:
`FUN_005724C0` (0x5724fc, 0x572514), `FUN_0065C3A0` (0x65c3d3),
`FUN_0065C3E0` (0x65c41b), `FUN_0065C4D0` (0x65c51a, 0x65c523) and
`FUN_006BD780` (0x6bde9a).

The function calls nothing, so there is no hook. Every case writes a 96-byte
buffer with a 16-byte guard on either side and calls the function with junk in
ECX, EAX, EBX, ESI and EDI. Two pointer modes are used:

* `nat`: the pointer is the buffer itself, so the byte touched is
  `buffer + (index >> 3)`; such a case keeps that offset inside the span the two
  guards cover, `[-0x10, 0x70)`, which makes the signed shift and the mask index
  observable.
* `mid`: the pointer is moved so the byte touched is a chosen buffer slot for any
  index, which lets the extreme indices 0x7fffffff, 0x80000000 and 0xffffffff run
  with the write inside the buffer.

The observables of a case are those three memory blocks, the returned EAX, the
ESP after the `ret`, and EIP == emu.RET_MAGIC. `--mutation-check` plants one
defect at a time in the model and requires each of them to be caught. Cases whose
named bit is already clear, and cases whose other bits are set, are what tells an
AND from the OR, the XOR and the store it could be mistaken for.

`d2d` has no counterpart of this function (`docs/research/re/bit-ops.md`).
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_EAX, UC_X86_REG_EIP, UC_X86_REG_ESP

import emu

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x410B50
MASK_TABLE = 0x6CE2E8          # MOV AL,byte ptr [EAX*4 + 0x6ce2e8]
CLEAR_MASKS = (0xFE, 0xFD, 0xFB, 0xF7, 0xEF, 0xDF, 0xBF, 0x7F)   # its low bytes
MASKS = (0x01, 0x02, 0x04, 0x08, 0x10, 0x20, 0x40, 0x80)         # bits_set 0x6ce268
CALL_LIMIT = 10000
SP_TOP = emu.STACK + emu.STACK_SIZE - 0x1000     # where emu.Emu.call starts
ARG_WORDS = 2                                  # RET 0x8 at 0x410b6d
BUF_SIZE, GUARD_SIZE = 96, 16
GUARD_BYTES = b"\xA5" * GUARD_SIZE
NAT = "nat"            # pointer = the buffer, the offset comes from the index
MID = "mid"            # pointer moved so the write lands in a chosen slot


def s32(value):
    """The signed reading of a dword, as the x86 registers see it."""
    return value - 0x100000000 if value >= 0x80000000 else value


def fill(pre):
    """The buffer a case starts with: a fixed pattern, its slot `pre` replaced."""
    data = bytearray((i * 7 + 3) & 0xFF for i in range(BUF_SIZE))
    data[pre[0]] = pre[1]
    return bytes(data)


class Rig:
    """One emulator; every case writes a fresh guard, buffer and guard."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)

    def run(self, index, mode, slot, pre, entry_ecx):
        """Call FUN_00410B50(pointer, index) and report the three blocks, the
        returned EAX and the ESP the frame and `ret 8` leave behind."""
        machine = self.machine
        low = machine.alloc(GUARD_SIZE)
        buffer = machine.alloc(BUF_SIZE)
        high = machine.alloc(GUARD_SIZE)
        if buffer != low + GUARD_SIZE or high != buffer + BUF_SIZE:
            raise SystemExit("harness: the three blocks are not contiguous")
        data = fill(pre)
        machine.mu.mem_write(low, GUARD_BYTES)
        machine.mu.mem_write(buffer, data)
        machine.mu.mem_write(high, GUARD_BYTES)
        if mode == MID:
            pointer = buffer + slot - (s32(index) >> 3)
        else:
            pointer = buffer
            if not -GUARD_SIZE <= (s32(index) >> 3) < BUF_SIZE + GUARD_SIZE:
                raise SystemExit(f"harness: index {index:#x} leaves the span")
        machine.call(FUNC, pointer & 0xFFFFFFFF, index & 0xFFFFFFFF,
                     ecx=entry_ecx,
                     regs={"eax": 0x11111111, "ebx": 0x22222222,
                           "esi": 0x33333333, "edi": 0x44444444},
                     limit=CALL_LIMIT)
        return {
            "memory": (bytes(machine.read(low, GUARD_SIZE)),
                       bytes(machine.read(buffer, BUF_SIZE)),
                       bytes(machine.read(high, GUARD_SIZE))),
            "returned": machine.mu.reg_read(UC_X86_REG_EAX),
            "esp": machine.mu.reg_read(UC_X86_REG_ESP),
            "eip": machine.mu.reg_read(UC_X86_REG_EIP),
        }


def locate(offset):
    """The block and the index inside it that a byte offset names, or None when
    the offset leaves the guard / buffer / guard span the harness compares."""
    if 0 <= offset < BUF_SIZE:
        return 1, offset
    if -GUARD_SIZE <= offset < 0:
        return 0, offset + GUARD_SIZE
    if BUF_SIZE <= offset < BUF_SIZE + GUARD_SIZE:
        return 2, offset - BUF_SIZE
    return None


def fixed_cases():
    """(index, mode, buffer slot for MID, (slot, byte) the buffer preset,
    incoming ECX).  Each bit of the mask domain once, both states of the bit the
    mask names (set and already clear), other bits of that byte set, the signed
    shift on both sides of 0 and the first / last slot."""
    zero, one = (48, 0x00), (48, 0x01)
    return [
        (0x00000000, NAT, 0, (48, 0xFF), 0x12345678),   # byte 0, bit 0 set with others
        (0x00000000, NAT, 0, one, 0x00000000),          # the same with the bit clear
        (0x00000001, NAT, 0, (48, 0xFF), 0),            # mask 0xFD of a set byte
        (0x00000002, NAT, 0, (48, 0x55), 0),            # mask 0xFB, other bits set
        (0x00000003, NAT, 0, (48, 0xAA), 0),
        (0x00000004, NAT, 0, (48, 0xEF), 0),            # mask 0xF7 into a mixed byte
        (0x00000005, NAT, 0, zero, 0),                  # mask 0xDF over a clear byte
        (0x00000006, NAT, 0, (48, 0xFF), 0),            # mask 0xBF of every bit set
        (0x00000007, NAT, 0, one, 0),                   # the last index of byte 0
        (0x00000008, NAT, 0, (48, 0xFF), 0xFFFFFFFF),   # the first index of byte 1
        (0x00000010, NAT, 0, one, 0),                   # mask 0xFE again, byte 2
        (0x00000020, NAT, 0, zero, 0),                  # mask 0x7F, byte 4
        (0x000000C0, NAT, 0, (48, 0xFF), 0),            # byte 24, mask 0xFE
        (0xFFFFFF80, NAT, 0, zero, 0),                  # -128: byte -16, mask 0xFE
        (0xFFFFFFFF, NAT, 0, one, 0),                   # -1: byte -1, mask 0x7F
        (0xFFFFFFF8, NAT, 0, (48, 0xFF), 0),            # -8: byte -1, mask 0xFE
        (0xFFFFFFF7, NAT, 0, zero, 0),                  # -9: byte -2, mask 0x7F
        (0xFFFFFF81, NAT, 0, one, 0),                   # -127: byte -16, mask 0xFE
        (0x00000370, NAT, 0, (48, 0xFF), 0),            # byte 110, in the high guard
        (0x00000009, MID, 0, one, 0xFFFFFFFF),          # junk in every register
        (0x0000000A, MID, 0, zero, 0x00000001),         # the first buffer slot
        (0x00000100, MID, BUF_SIZE - 1, (BUF_SIZE - 1, 0xFF), 0),   # the last one
        (0x00000FFF, MID, 1, zero, 0),                  # byte 511 of the pointer
        (0x80000000, MID, 48, one, 0),                  # byte -0x10000000, mask 0xFE
        (0x7FFFFFFF, MID, 48, zero, 0),                 # byte 0x0FFFFFFF, mask 0x7F
        (0x7FFFFFF8, MID, 0, (0, 0xA5), 0),             # the guard above nothing
    ]


def random_case(rng):
    index = rng.choice([
        rng.getrandbits(32),
        rng.randint(-64, 511),
        rng.choice([0, 1, 7, 8, 0xFFFFFFFF, 0x80000000, 0x7FFFFFFF]),
        8 * rng.randint(0, 60) | rng.randint(0, 7),
    ]) & 0xFFFFFFFF
    slot = rng.choice([0, 1, 2, BUF_SIZE - 2, BUF_SIZE - 1, 48,
                       rng.randrange(BUF_SIZE)])
    pre = (rng.randrange(BUF_SIZE), rng.getrandbits(8))
    mode = MID if rng.getrandbits(1) or not -GUARD_SIZE <= (s32(index) >> 3) \
        < BUF_SIZE + GUARD_SIZE else NAT
    return (index, mode, slot, pre, rng.getrandbits(32))


def model(case, mutation=None):
    """What FUN_00410B50 should do, from the disassembly only.  The expectation
    is built from the inputs and the table constants, never from the run."""
    index, mode, slot, pre, entry_ecx = case
    signed = s32(index)
    offset = slot if mode == MID else signed >> 3       # SAR ECX,3 / the pointer
    mask = CLEAR_MASKS[index & 7]                       # AND EAX,7, then the byte
    if mutation == "mask_index_shift":
        mask = CLEAR_MASKS[(offset & 7) & 7]            # bug: the mask from the offset
    elif mutation == "mask_table_set":
        mask = MASKS[index & 7]                         # bug: bits_set's table
    elif mutation == "mask_table_word":
        mask = CLEAR_MASKS[(index & 7) >> 1]            # bug: the table by word
    elif mutation == "mask_byte_unscaled":
        mask = (0xFE, 0xFF, 0xFF, 0xFF, 0xFD, 0xFF, 0xFF, 0xFF)[index & 7]
    if mode == NAT:
        if mutation == "offset_shift_2":
            offset = signed >> 2                        # bug: a byte, not a qword
        elif mutation == "offset_unsigned":
            offset = (index & 0xFFFFFFFF) >> 3          # bug: the index unsigned
        elif mutation == "offset_plus_one":
            offset += 1                                 # bug: the wrong byte
        elif mutation == "offset_uses_ecx":
            offset += entry_ecx & 0xF                   # bug: the junk ECX folded in
        elif mutation == "offset_uses_ebx":
            offset += 0x22222222 & 0xF                  # bug: the junk EBX folded in
    blocks = [bytearray(GUARD_BYTES), bytearray(fill(pre)), bytearray(GUARD_BYTES)]
    spot = locate(offset)
    written = None
    if spot is not None and mutation != "store_dropped":
        block, at = spot
        value = blocks[block][at]
        if mutation == "and_is_or":
            value |= mask                               # bug: bits_set 0x410b10
        elif mutation == "and_is_xor":
            value ^= mask                               # bug: bits_toggle 0x410b70
        elif mutation == "and_is_store":
            value = mask                               # bug: a store, not an AND
        elif mutation == "and_is_add":
            value = (value + mask) & 0xFF               # bug: add, not AND
        else:
            value &= mask                               # AND byte ptr [ECX],AL
        blocks[block][at] = value
        written = (block, at, value)
        if mutation == "writes_two_bytes":
            blocks[block][(at + 1) % len(blocks[block])] &= mask
        elif mutation == "guard_written":
            blocks[0][at] = blocks[1][at]               # bug: a guard block too
    # store_dropped writes nothing.  A defect whose offset leaves the three
    # blocks predicts a write outside the compared memory, which the model shows
    # the same way; the run always ANDs one byte inside it.
    returned = mask
    if mutation == "return_zero":
        returned = 0                                    # bug: no value returned
    elif mutation == "return_index":
        returned = index & 7                            # bug: the bit, not the mask
    elif mutation == "return_byte":
        returned = written[2] if written else fill(pre)[pre[0]]
    esp = SP_TOP - 4 * (1 + ARG_WORDS) + 4 + 4 * ARG_WORDS
    if mutation == "frame_not_popped":
        esp = SP_TOP - 4 * (1 + ARG_WORDS)              # bug: no POP EBP, no RET 0x8
    elif mutation == "ret_no_cleanup":
        esp = SP_TOP - 4 * (1 + ARG_WORDS) + 4          # bug: a plain RET
    return {"memory": tuple(bytes(b) for b in blocks), "returned": returned,
            "esp": esp}


MUTATIONS = (
    "and_is_or", "and_is_xor", "and_is_store", "and_is_add", "mask_index_shift",
    "mask_table_set", "mask_table_word", "mask_byte_unscaled", "offset_shift_2",
    "offset_unsigned", "offset_plus_one", "offset_uses_ecx", "offset_uses_ebx",
    "store_dropped", "writes_two_bytes", "guard_written", "return_zero",
    "return_index", "return_byte", "frame_not_popped", "ret_no_cleanup",
)

KEYS = ("memory", "returned", "esp")


def check(rig, seed, count, mutation=None):
    """Run the fixed cases then random ones; return a message on the first
    difference between the run and the model, else None."""
    rng = random.Random(seed)
    cases = fixed_cases()
    while len(cases) < count:
        cases.append(random_case(rng))
    for number, case in enumerate(cases):
        got = rig.run(*case)
        want = model(case, mutation)
        for key in KEYS:
            if got[key] != want[key]:
                return (f"case {number} FUN_{FUNC:08x} inputs={case!r} {key}: "
                        f"got={got[key]!r} want={want[key]!r}")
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
    print(f"ok: {max(args.count, len(fixed_cases()))} cases for FUN_{FUNC:08x}")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(rig, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught FUN_{FUNC:08x}.{mutation}: {caught[:140]}")


if __name__ == "__main__":
    main()