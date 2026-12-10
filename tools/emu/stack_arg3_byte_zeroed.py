# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_00586c40 (zero the byte at its third stack argument, return the masked pointer) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python stack_arg3_byte_zeroed.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 00586c40

FUN_00586c40 is a 15-byte leaf, disassembled at 0x586c40..0x586c4c:

    push ebp ; mov ebp,esp
    mov eax,[ebp+0x10]      ; the third stack argument (a pointer), after ret 0xc's three dwords
    mov byte ptr [eax],0    ; store one zero byte there
    xor al,al               ; low register byte to zero
    pop ebp
    ret 0xc                  ; drops three dword arguments

Ghidra decompiles it as `*param_3 = 0` with param_1/param_2 ignored; the pointer
argument is the third one pushed by a caller, i.e. [EBP+0x10] once the frame slot
for EBP is accounted for. EAX at return is that pointer with its low byte forced
to zero: ptr & 0xFFFFFF00. No hook is installed because the function calls nothing.

XrefsTo on the address finds nothing, and a scan of absolute dwords in the data
sections finds no stored pointer either: an orphan sitting between two Act 5 quest
helpers (0x586b50 block_for and 0x586c50 Malah's "!" check; quests-act5.md). The
model below came from the disassembly, and four mutants pin each observable.

Each case lays a guard / buffer / guard triple filled with deterministic junk, then
calls the function with two junk dwords and the target address as the third
argument. Offsets inside the buffer touch the middle block; offsets beyond either
side touch a guard block, which stays untouched apart from the one byte this store
names; the whole span is compared once per case.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_EAX

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x586C40
MASK = 0xFFFFFF00

GUARD_SIZE = 16
BUF_SIZE = 96
SPAN_LO = -GUARD_SIZE          # the first offset a slot may name inside the span
SPAN_HI = BUF_SIZE + GUARD_SIZE
CALL_LIMIT = 40


class CaseFailure(Exception):
    pass


def expected(pointer, mode=None):
    """The returned EAX game.exe should produce for one call."""
    if mode == "return_zero":
        return 0
    if mode == "return_raw_pointer":
        return pointer          # low byte not cleared by the XOR AL,AL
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
    rng = random.Random(0xD2DE)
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
    print(f"ok: {made} cases for FUN_00586c40 stack_arg3_byte_zeroed")

    if args.mutation_check:
        for mode in ("return_zero", "return_raw_pointer", "clears_arg2", "no_write"):
            caught = False
            for slot in range(SPAN_LO, SPAN_HI):
                try:
                    check(harness, slot, mode=mode)
                except CaseFailure:
                    caught = True
                    break
            if not caught:
                raise SystemExit(f"mutant {mode} was not caught")
            print(f"caught FUN_00586c40.{mode}")
        print("mutants ok")


if __name__ == "__main__":
    main()