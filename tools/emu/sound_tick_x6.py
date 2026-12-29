# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify game.exe 1.14d's six-fold sound tick FUN_004e4240 against a model written from its
disassembly.

Run: cd tools/emu && ./.venv/bin/python sound_tick_x6.py --exe /path/to/game.exe
--mutation-check (no shebang; the sha256 of the exe is checked)

# gaps-runs: 004e4240

    004e4240  PUSH ESI
    004e4241  MOV ESI,EAX                     ; the one argument, a sound index base
    004e4243  PUSH EDI
    004e4244  LEA ESI,[ESI*0x4 + 0xa9c]       ; first index of the three passes
    004e424b  MOV EDI,0x3                     ; three passes
    004e4250  MOV EDX,0x1                     ; what each call adds
    004e4255  MOV ECX,ESI
    004e4257  CALL 0x004822b0                 ; the entry of that index
    004e425c  LEA ECX,[ESI + 0x18]            ; and one 0x18 above it
    004e425f  MOV EDX,0x1
    004e4264  CALL 0x004822b0
    004e4269  ADD ESI,0x30                    ; next pass starts 0x30 further on
    004e426c  SUB EDI,0x1
    004e426f  JNZ 0x004e4250
    004e4271  POP EDI
    004e4272  POP ESI
    004e4273  RET

(`Disasm 004E4240..004E42E0`, 160 bytes, read on 2026-12-21; this entry ends at the `RET` of
0x4e4273 and FUN_004e4280 starts at 0x4e4280.) One argument in EAX, no stack words, a plain `ret`,
and only ESI and EDI saved. It asks `FUN_004822b0` six times — three passes of two — with the index
`EAX*4 + 0xa9c` and its two neighbours 0x18 above it, each pass 0x30 further on, and EDX always 1:
the amount `FUN_004822b0` adds to `[entry + 0x8a]` (`Disasm 004822B0..00482370`, which takes that
index against the count at `DAT_007bc9a4` and the record base at `DAT_007bc9a0`). Nothing is
written by this function itself, and EAX on its way out is whatever the last of those calls left
there.

The `LEA` scales by four inside 32 bits, so a base above 0x3fffffff wraps and the indices do with
it. names.tsv:1539 and unnamed-frontier.md:196 name this `sound_tick_x6`; `XrefsTo 004e4240` lists
two sites, both in `FUN_004e42e0` (0x4e4618 and 0x4e4623), each passing `[EDI + 0x1c]` then
`[EDI + 0x20]` after a test for zero (`Disasm 004E45A0..004E4640`) — the same range of indices as
the `0xaa0` to `0xb3d` loop above them, which is what makes four a plausible scaling.

The oracle hooks `FUN_004822b0`, so this checks the six requests and what comes back of the machine,
not that entry's own arithmetic. Every case records the ordered log of those calls with both of
their arguments, EAX at the end, ECX and EDX (the last request's, since a hooked call leaves them),
EBX/ESI/EDI/EBP/ESP/EIP, and no memory at all is written — a block pattern-filled before the call
is compared after it. `--mutation-check` plants one defect at a time in the model:
`passes_two`, `passes_four`, `second_call_at_0x20`, `second_call_skipped`, `step_0x18`,
`base_not_scaled`, `base_offset_wrong`, `amount_zero`, `requests_swapped`, `esi_not_restored` and
`stack_imbalanced`.

Fixed cases take the small bases a caller could hold, the two that wrap and one far above them.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import (UC_X86_REG_EBP, UC_X86_REG_EBX, UC_X86_REG_ECX,
                               UC_X86_REG_EDX, UC_X86_REG_EIP, UC_X86_REG_ESI,
                               UC_X86_REG_EDI, UC_X86_REG_ESP)

import emu

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x4E4240
TICK = 0x4822B0                 # (ECX an index, EDX an amount); hooked here, its own code aside
PASSES = 3                      # the counter's start value
BASE_INDEX_OFF = 0xA9C          # what the first LEA adds to a scaled base
FIRST_STEP = 0x18               # the second request of a pass
PASS_STEP = 0x30                # where the next pass starts
AMOUNT = 1                      # EDX on every request
BLOCK_SIZE = 0x40

MASK32 = 0xFFFFFFFF
STUB_ANSWER = 0x5EEDBEEF        # what a hooked TICK leaves in EAX, which is all this returns
# Registers a caller leaves behind. This function saves ESI and EDI and restores both.
INCOMING_EAX = 0x2              # bases small enough that the indices stay in range
INCOMING_EBX = 0x0B1EBAAD
INCOMING_ESI = 0x4E4240A
INCOMING_EDI = 0x29A0BEEF
INCOMING_EBP = 0xBEEFBAAD


def fill(size, step):
    """The bytes a block holds before the call: this function writes none of them."""
    return bytearray((step + 0x1F * offset) & 0xFF for offset in range(size))


class Case:
    """The argument EAX carries."""

    def __init__(self, base=INCOMING_EAX):
        self.base = base & MASK32

    def __repr__(self):
        return f"base={self.base:#x}"


class Rig:
    """One emulator; `FUN_004822b0` is hooked so its six requests can be read off."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        self.requests = ()
        # ECX and EDX are in registers here, so the stub takes no stack word.
        self.machine.hook(TICK, lambda current: self.on_tick(current), 0)

    def on_tick(self, machine):
        self.requests += (("tick", machine.mu.reg_read(UC_X86_REG_ECX),
                           machine.mu.reg_read(UC_X86_REG_EDX)),)
        return STUB_ANSWER

    def run(self, case):
        """Call FUN_004e4240 with that base over a pattern-filled block."""
        machine = self.machine
        block = machine.alloc(BLOCK_SIZE + 16)
        machine.mu.mem_write(block, bytes(fill(BLOCK_SIZE, 0x2A)))
        block_before = bytes(machine.read(block, BLOCK_SIZE))

        self.requests = ()
        eax = machine.call(FUNC, regs={"eax": case.base, "ebx": INCOMING_EBX,
                                       "esi": INCOMING_ESI, "edi": INCOMING_EDI,
                                       "ebp": INCOMING_EBP}, limit=1000)
        return {
            "block": block,
            "requests": self.requests,          # read after the call, not while building this dict
            "eax": eax,
            "ecx": machine.mu.reg_read(UC_X86_REG_ECX),
            "edx": machine.mu.reg_read(UC_X86_REG_EDX),
            "ebx": machine.mu.reg_read(UC_X86_REG_EBX),
            "esi": machine.mu.reg_read(UC_X86_REG_ESI),
            "edi": machine.mu.reg_read(UC_X86_REG_EDI),
            "ebp": machine.mu.reg_read(UC_X86_REG_EBP),
            "esp": machine.mu.reg_read(UC_X86_REG_ESP),
            "eip": machine.mu.reg_read(UC_X86_REG_EIP),
            "block_after": bytes(machine.read(block, BLOCK_SIZE)),
            "block_before": block_before,
        }


# One argument and no stack words: a plain ret leaves the stack where it was found.
ENTRY_SP = emu.STACK + emu.STACK_SIZE - 0x1000


def layout(base, mutation=None):
    """The loop's own numbers for one base: where it starts, how far apart its passes are and what
    each request asks for. Every mutant bends one of them."""
    scale = 1 if mutation == "base_not_scaled" else 4
    offset = BASE_INDEX_OFF + (4 if mutation == "base_offset_wrong" else 0)
    step = FIRST_STEP if mutation == "step_0x18" else PASS_STEP
    neighbour = 0x20 if mutation == "second_call_at_0x20" else FIRST_STEP
    amount = 0 if mutation == "amount_zero" else AMOUNT
    pass_count = {"passes_two": 2, "passes_four": 4}.get(mutation, PASSES)
    return (scale, offset, step, neighbour, amount, pass_count)


def indices(base, mutation=None):
    """The six (index, amount) pairs this function asks for, in order."""
    scale, offset, step, neighbour, amount, pass_count = layout(base, mutation)
    start = ((base * scale + offset) & MASK32)
    pairs = []
    for number in range(pass_count):
        index = (start + step * number) & MASK32
        pair = (("tick", index, amount),)
        if mutation != "second_call_skipped":
            pair += (("tick", (index + neighbour) & MASK32, amount),)
        pairs += tuple(reversed(pair)) if mutation == "requests_swapped" else pair
    return tuple(pairs)


def model(case, got, mutation=None):
    """What it does: six requests for three passes of two, ESI and EDI put back, nothing written,
    and EAX holding what the last request left."""
    scale, offset, step, neighbour, amount, pass_count = layout(case.base, mutation)
    start = (case.base * scale + offset) & MASK32
    last = ((start + step * (pass_count - 1) + neighbour) & MASK32 if pass_count else start)
    return {
        "requests": indices(case.base, mutation),
        "eax": STUB_ANSWER,
        "ecx": last,                                             # the last request's own ECX
        "edx": AMOUNT,
        "ebx": INCOMING_EBX,
        "esi": INCOMING_ESI if mutation != "esi_not_restored" else (start & MASK32),
        "edi": INCOMING_EDI,
        "ebp": INCOMING_EBP,
        "esp": ENTRY_SP + (8 if mutation == "stack_imbalanced" else 0),
        "eip": emu.RET_MAGIC,
        "block_after": got["block_before"],
    }


MUTATIONS = (
    "passes_two", "passes_four", "second_call_at_0x20", "second_call_skipped", "step_0x18",
    "base_not_scaled", "base_offset_wrong", "amount_zero", "requests_swapped", "esi_not_restored",
    "stack_imbalanced",
)

KEYS = ("requests", "eax", "ecx", "edx", "ebx", "esi", "edi", "ebp", "esp", "eip", "block_after")


def check(rig, seed, count, mutation=None):
    """Run the fixed cases then random ones; return a message on the first
    difference between the run and the model, else None."""
    rng = random.Random(seed)
    cases = list(fixed_cases())
    while len(cases) < count:
        cases.append(random_case(rng))
    for number, case in enumerate(cases):
        got = rig.run(case)
        want = model(case, got, mutation)
        for key in KEYS:
            if got[key] != want[key]:
                return (f"case {number} FUN_{FUNC:08x} inputs={case!r} {key}: "
                        f"got={got[key]!r} want={want[key]!r}")
    return None


def fixed_cases():
    """The small bases a caller holds, the two that wrap and one far above them."""
    return (
        Case(0),                                       # a base of none; the caller tests it away
        Case(1),
        Case(2),
        Case(INCOMING_EAX),
        Case(8),
        Case(0x3FFFFFFF),                              # 4 * that plus 0xa9c is the last wrapped one
        Case(0x40000000),                              # and past it the scale wraps to 0xa9c again
        Case(MASK32),                                  # a base read as negative
    )


def random_case(rng):
    return Case(rng.choice((0, 1, 2, 8, 0x2A, rng.getrandbits(32))))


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
    print(f"ok: {max(args.count, len(fixed_cases()))} cases for FUN_{FUNC:08x} sound_tick_x6")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(rig, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught FUN_{FUNC:08x}.{mutation}: {caught[:140]}")


if __name__ == "__main__":
    main()
