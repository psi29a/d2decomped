# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_0058f9b0 (the Act 5 record's +0xe8 byte-clear callback) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python quest_record_byte_clear.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 0058f9b0

FUN_0058f9b0 is the instruction-level twin of FUN_00586c40 (stack_arg3_byte_zeroed,
traced in T249 and documented there): a 15-byte leaf that stores one zero byte at
its third stack argument ([ebp+0x10] once the frame slot is counted) and returns
that pointer with its low byte cleared. What differs is provenance — this copy is
stored at record +0xe8 by the quest-record constructor FUN_0058fa20 (the same one
that stores FUN_0058f8f0 at +0xa0, T251), so it runs as a per-record callback for
the Act 5 quest-0x24 row rather than sitting unreferenced.

The oracle is the T249 harness with the function address swapped: guard / buffer
/ guard span, junk arguments, four mutants on the store and the return mask.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_EAX

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x58F9B0
MASK = 0xFFFFFF00

GUARD_SIZE = 16
BUF_SIZE = 96
SPAN_LO = -GUARD_SIZE
SPAN_HI = BUF_SIZE + GUARD_SIZE
CALL_LIMIT = 40


class CaseFailure(Exception):
    pass


def expected(pointer, mode=None):
    """The returned EAX game.exe should produce for one call."""
    if mode == "return_zero":
        return 0
    if mode == "return_raw_pointer":
        return pointer          # the low byte was not cleared
    return pointer & MASK


def span_expectation(pre_blocks, slot, mode):
    """Apply the model to a pre-image and return the expected three blocks."""
    stores = mode in (None, "return_zero", "return_raw_pointer")
    blocks = [bytearray(b) for b in pre_blocks]
    if stores:
        if slot < 0:
            blocks[0][slot + GUARD_SIZE] = 0
        elif slot >= BUF_SIZE:
            blocks[2][slot - BUF_SIZE] = 0
        else:
            blocks[1][slot] = 0
    return [bytes(b) for b in blocks]


class Harness:
    """One emulator; each case writes a fresh guard, buffer and guard."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)

    def run(self, slot):
        machine = self.machine
        low = machine.alloc(GUARD_SIZE)
        buffer = machine.alloc(BUF_SIZE)
        high = machine.alloc(GUARD_SIZE)
        pre = (b"\x11" * GUARD_SIZE,
               bytes((j * 7 + slot * 13 + 0xC5) & 0xFF for j in range(BUF_SIZE)),
               b"\x22" * GUARD_SIZE)
        machine.mu.mem_write(low, pre[0])
        machine.mu.mem_write(buffer, pre[1])
        machine.mu.mem_write(high, pre[2])
        pointer = buffer + slot
        # cdecl frame: two junk dwords first, the target pointer third ([EBP+0x10]).
        machine.call(FUNC, 0x23456789, 0xABCDEF01, pointer & 0xFFFFFFFF, limit=CALL_LIMIT)
        got = (bytes(machine.read(low, GUARD_SIZE)),
               bytes(machine.read(buffer, BUF_SIZE)),
               bytes(machine.read(high, GUARD_SIZE)))
        return {"pointer": pointer, "pre": pre, "post": got,
                "returned": machine.mu.reg_read(UC_X86_REG_EAX)}


def fixed_slots():
    """Offsets covering each side of the span boundaries, plus a deterministic random tail."""
    slots = [-GUARD_SIZE, -(GUARD_SIZE // 2), -1, 0, GUARD_SIZE // 2, BUF_SIZE - 1,
             BUF_SIZE, BUF_SIZE + GUARD_SIZE // 2]
    rng = random.Random(0xF9B0)
    while len(slots) < 32:
        slots.append(rng.randrange(SPAN_LO, SPAN_HI))
    return slots


def check(harness, slot, mode=None):
    got = harness.run(slot)
    pointer = got["pointer"]
    want_ret = expected(pointer, mode)
    want_span = span_expectation(got["pre"], slot, mode)
    if got["returned"] != (want_ret & 0xFFFFFFFF):
        raise CaseFailure(f"slot {slot}: eax=0x{got['returned']:08x} want=0x{want_ret:08x}")
    for i, (g, w) in enumerate(zip(got["post"], want_span, strict=False)):
        if g != w:
            where = next(j for j, (a, b) in enumerate(zip(g, w, strict=False)) if a != b)
            raise CaseFailure(f"slot {slot}: block {i} differs at byte 0x{where:#x}")


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--count", type=int, default=32)
    parser.add_argument("--seed", type=int, default=20261209)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count <= 0:
        raise SystemExit("--count must be greater than 0")
    exe = args.exe
    env_var = os.environ.get("D2_GAME_EXE")
    if exe is None:
        exe = Path(env_var) if env_var else Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != GAME_SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")

    harness = Harness(str(exe))
    rng = random.Random(args.seed)
    made = 0
    slots = fixed_slots()
    while made < args.count:
        slot = slots[made] if made < len(slots) else rng.randrange(SPAN_LO, SPAN_HI)
        check(harness, slot)
        made += 1
    print(f"ok: {made} cases for FUN_0058f9b0 quest_record_byte_clear")

    if args.mutation_check:
        for mode in ("return_zero", "return_raw_pointer", "no_write"):
            caught = False
            for slot in range(SPAN_LO, SPAN_HI):
                try:
                    check(harness, slot, mode=mode)
                except CaseFailure:
                    caught = True
                    break
            if not caught:
                raise SystemExit(f"mutant {mode} was not caught")
            print(f"caught FUN_0058f9b0.{mode}")
        print("mutants ok")


if __name__ == "__main__":
    main()