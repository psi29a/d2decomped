# SPDX-License-Identifier: GPL-3.0-or-later
"""FUN_00415160 on game.exe 1.14d, against a model written from its disassembly.

Run: cd tools/emu && .venv/bin/python copy_four_dwords.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_00415160

`FUN_00415160` (`0x415160..0x41517f`, 14 instructions) takes the destination in
`ECX` and the source pointer as its one stack word, and `ret 0x4`:

    EAX = ECX; ECX = [EBP+8]                       (source)
    EDX = [ECX];     [EAX]     = EDX
    EDX = [ECX+4];   [EAX+0x4] = EDX
    EDX = [ECX+8];   [EAX+0x8] = EDX
    ECX = [ECX+0xc]; [EAX+0xc] = ECX
    POP EBP; RET 0x4

Four dwords, copied one at a time from low offset to high offset, no `CALL`, no
branch and no null test on either pointer.  `EAX` keeps the incoming `ECX` for
the whole body, so `EAX` at the `ret` is the destination pointer and `ECX` at
the `ret` is the last dword the source's `+0xc` held when it was read.

Because the copy is four separate loads and stores, an overlap between the two
records is visible: with the destination at source+4 the fourth store lands on
the source's own `+0x8` slot after that slot was read, and a copy that walked
the dwords from the top down would leave different bytes.  The cases run the
destination and the source apart, on the same record, adjacent and overlapping
by 4 bytes in both directions, and check the whole block.

The observables of a case are the 64 bytes of the block that holds both records
(48 bytes of data plus a 16-byte guard past the offsets the function may reach),
a second heap block, the source-pointer stack word, `EAX` and `ECX` at the
`ret`, `ESP` and `EIP == emu.RET_MAGIC`.  `--mutation-check` plants one defect
at a time in the model and requires each of them to be caught.

`d2d` has no counterpart of this function.
"""
import argparse
import hashlib
import os
import random
import struct
from pathlib import Path

from unicorn.x86_const import (UC_X86_REG_EAX, UC_X86_REG_ECX, UC_X86_REG_EIP,
                               UC_X86_REG_ESP)

import emu

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x415160
WORDS = 4
WORD_SIZE = 4
RECORD = WORDS * WORD_SIZE          # 16 bytes copied
DATA = 48                           # the offsets the function may reach
GUARD = 16
BLOCK = DATA + GUARD
CLEANUP = 0x4                       # RET 0x4 at 0x41517f
MASK = 0xFFFFFFFF
BOUNDARY = (0, 1, 0x7FFFFFFF, 0x80000000, 0xFFFFFFFF)
CALL_LIMIT = 100000
SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000      # where emu.Emu.call starts
ENTRY_ESP = SP_INIT - 8             # one stack word plus the return address
KEYS = ("block", "other", "source_word", "returned_offset", "ecx", "esp")


def layout(case):
    """The initial 64-byte block for a case: the source's four dwords at
    `src_off` and the destination's four at `dst_off`, the rest zero.  Shared
    with the rig so both start from the same bytes; the expected result comes
    only from the model's copy."""
    source, dest, (src_off, dst_off) = case
    block = bytearray(BLOCK)
    for offset, values in ((src_off, source), (dst_off, dest)):
        for index, value in enumerate(values):
            struct.pack_into("<I", block, offset + WORD_SIZE * index, value & MASK)
    return bytes(block), src_off, dst_off


class Rig:
    """One emulator; each case also fills a second heap block that the function
    has no reason to touch."""

    def __init__(self, exe, seed):
        self.machine = emu.Emu(exe)
        self.rng = random.Random(seed ^ 0x5EED)

    def run(self, case):
        """Call FUN_00415160 with ECX the destination and the source on the stack."""
        machine = self.machine
        block_bytes, src_off, dst_off = layout(case)
        block = machine.alloc(BLOCK)
        machine.mu.mem_write(block, block_bytes)
        other = machine.alloc(BLOCK)
        other_bytes = bytes((i * 11 + 5) & 0xFF for i in range(BLOCK))
        machine.mu.mem_write(other, other_bytes)
        machine.call(FUNC, block + src_off, ecx=block + dst_off, limit=CALL_LIMIT)
        mu = machine.mu
        return {
            "block": machine.read(block, BLOCK),
            "other": machine.read(other, BLOCK) == other_bytes,
            "source_word": machine.r32(ENTRY_ESP + 4) == block + src_off,
            "returned_offset": mu.reg_read(UC_X86_REG_EAX) - block,
            "ecx": mu.reg_read(UC_X86_REG_ECX),
            "esp": mu.reg_read(UC_X86_REG_ESP),
            "eip": mu.reg_read(UC_X86_REG_EIP),
            "expected_offset": dst_off,
        }


def fixed_cases():
    """(source dwords, destination dwords, (source offset, destination offset)):
    the records apart, on the same bytes, adjacent and overlapping by 4 bytes in
    both directions, with the boundary values in both records."""
    layouts = ((0, RECORD), (0, 0), (0, WORD_SIZE), (RECORD, 0), (RECORD, WORD_SIZE),
               (WORD_SIZE, 0))
    source_sets = [(0xFFFFFFFF, 0x80000000, 0x7FFFFFFF, 1), (0, 0, 0, 0), (1, 1, 1, 1),
                   (0x11111111, 0x22222222, 0x33333333, 0x44444444),
                   (0xFFFFFFFF, 0x80000000, 0x7FFFFFFF, 1)]
    dest_sets = [(0x5A5A5A5A,) * WORDS, (0, 0, 0, 0), (0x7FFFFFFF, 0x80000000, 1, 0xFFFFFFFF),
                 (0xDEADBEEF, 0x12345678, 0x9ABCDEF0, 0x0F0F0F0F)]
    cases = []
    for source, dest, (src_off, dst_off) in ((s, d, l) for s in source_sets for d in dest_sets
                                             for l in layouts):
        cases.append((source, dest, (src_off, dst_off)))
    return cases


def random_case(rng):
    def words():
        return tuple(rng.getrandbits(32) if rng.random() < 0.7 else rng.choice(BOUNDARY)
                     for _ in range(WORDS))
    return (words(), words(), rng.choice(((0, RECORD), (0, 0), (0, WORD_SIZE),
                                          (RECORD, 0), (RECORD, WORD_SIZE), (WORD_SIZE, 0))))


def copy(source, dest, source_offset, dest_offset, steps, skipped=(), source_stride=1):
    """The block after the copy: each step reads the source dword at
    `source_offset + source_stride * 4 * index` and writes the destination dword
    at `dest_offset + 4 * index`, in the order `steps` gives.  Overlap therefore
    depends on that order, which is what the cases test."""
    block = bytearray(layout((source, dest, (source_offset, dest_offset)))[0])
    for index in steps:
        if index in skipped:
            continue
        value = struct.unpack_from("<I", block, source_offset + source_stride * WORD_SIZE * index)[0]
        struct.pack_into("<I", block, dest_offset + WORD_SIZE * index, value)
    return bytes(block)


def model(case, got, mutation=None):
    """What FUN_00415160 should do, from the disassembly only: the block comes
    from the case's own bytes and the four load/store pairs in order."""
    source, dest, (src_off, dst_off) = case
    if mutation == "source_is_destination":                # bug: the source comes from ECX
        src_off = dst_off
    steps = list(range(WORDS))
    if mutation == "word_order_backward":                  # bug: the top dword first
        steps.reverse()
    elif mutation == "swap_first_two":
        steps = [1, 0, 2, 3]
    elif mutation == "swap_last_two":
        steps = [0, 1, 3, 2]
    elif mutation == "copies_three_words":
        steps = steps[:-1]
    elif mutation == "copies_five_words":                  # bug: one dword into the guard
        steps = steps + [WORDS]
    elif mutation == "no_copy":
        steps = []
    skipped = (2,) if mutation == "third_store_dropped" else ()
    stride = 2 if mutation == "source_stride_eight" else 1  # bug: the source offsets are +8
    result = copy(source, dest, src_off, dst_off, steps, skipped, stride)
    ecx = struct.unpack_from("<I", result, dst_off + 3 * WORD_SIZE)[0]
    if mutation == "ecx_keeps_source":                     # bug: ECX still the source pointer
        ecx = 0
    if mutation == "returns_zero":
        returned = 0
    elif mutation == "returns_source_offset":
        returned = src_off
    else:
        returned = got["expected_offset"]
    if mutation == "writes_other":                         # bug: claims the second block moved
        other = False
    else:
        other = True                                        # the second block stays unchanged
    # bug: claims the frame wrote the source pointer back
    source_word = False if mutation == "writes_stack" else True
    esp = ENTRY_ESP + 4 + CLEANUP
    if mutation == "cleanup_0x0":                          # bug: a plain RET
        esp = ENTRY_ESP + 4
    elif mutation == "cleanup_0x8":                        # bug: RET 0x8
        esp = ENTRY_ESP + 12
    return {
        "block": result,
        "other": other,
        "source_word": source_word,
        "returned_offset": returned,
        "ecx": ecx,
        "esp": esp,
    }


MUTATIONS = (
    "source_is_destination", "word_order_backward", "swap_first_two", "swap_last_two",
    "copies_three_words", "copies_five_words", "source_stride_eight", "no_copy",
    "third_store_dropped", "ecx_keeps_source", "returns_zero", "returns_source_offset",
    "writes_other", "writes_stack", "cleanup_0x0", "cleanup_0x8",
)


def check(rig, seed, count, mutation=None):
    """Run the fixed cases then random ones; return a message on the first
    difference between the run and the model, else None."""
    rng = random.Random(seed)
    rig.rng.seed(seed ^ 0x5EED)
    cases = fixed_cases()
    while len(cases) < count:
        cases.append(random_case(rng))
    for number, case in enumerate(cases):
        got = rig.run(case)
        want = model(case, got, mutation)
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
    rig = Rig(str(exe), args.seed)
    difference = check(rig, args.seed, args.count)
    if difference:
        raise SystemExit(f"FAIL {difference}")
    print(f"ok: {max(args.count, len(fixed_cases()))} cases for FUN_{FUNC:08x} (copy_four_dwords)")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(rig, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught FUN_{FUNC:08x}.{mutation}: {caught[:140]}")


if __name__ == "__main__":
    main()
