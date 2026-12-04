# SPDX-License-Identifier: GPL-3.0-or-later
"""FUN_00411D40 on game.exe 1.14d, against a model written from its disassembly.

Run: cd tools/emu && .venv/bin/python debug_mem_flags.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_00411d40

`FUN_00411D40` (`0x411d40..0x411d8f`, 28 instructions) is a leaf.  Two stack
arguments and `ret 8`:

    CL = [EBP+0xc] (the low byte of arg2, the flags)      EAX = [EBP+0x8] (arg1, the value)
    TEST CL,1; JZ +   EDX = EAX & 1        -> MOV [0x7784c4],EDX   ("Debug Memory")
    TEST CL,8; JZ +   EDX = (EAX >> 3) & 1 -> MOV [0x7788cc],EDX   (the 0xee fill switch)
    TEST CL,4; JZ +   EDX = (EAX >> 2) & 1 -> MOV [0x776cbc],EDX   ("Protect Memory")
    TEST CL,2; JZ +   EAX = (EAX >> 1) & 1 -> MOV [0x7784c0],EAX
    POP EBP; RET 8

Each of the four `TEST CL`/`JZ` pairs guards one store: with flag bit set the
function stores one bit of the value, `(value >> shift) & 1` with shift 0, 3, 2
and 1, into the global that the SMemAlloc side reads as its debug switch
(`docs/research/re/chat-ignorelist.md`: `DAT_007784c4` "Debug Memory",
`DAT_00776cbc` "Protect Memory", `DAT_007788cc` the 0xee fill, `DAT_007784c0`);
with the flag bit clear that global keeps its content.  Only the low byte of the
second argument is read.  EAX at the `ret` is `(value >> 1) & 1` when flag bit 1
ran (that branch is the one that overwrites EAX) and the value itself otherwise;
`ret 8` leaves ESP 12 bytes above the entry ESP.

The observables of a case are the four globals, seven neighbouring dwords that
must keep their sentinels (0x7784b8/0xbc/0xc8, 0x776cb8/0xc0, 0x7788c8/0xd0),
the two argument slots (which must still hold the arguments), the returned EAX,
the junk values EBX/ESI/EDI leave with, the ESP after `ret 8` and
EIP == emu.RET_MAGIC.  The flags domain is the four low bits, so the fixed cases
enumerate flags 0..15 with an all-ones, an all-zero and each single bit of the
value, plus the counts of the ignored upper bits (`0xf0`, `0x10`, `0x101`,
`0x12340001`).  `--mutation-check` plants one defect at a time in the model and
requires each of them to be caught.

XrefsTo: 0 callers (2026-12-04).  `d2d` has no counterpart of this function.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import (UC_X86_REG_EAX, UC_X86_REG_EBX, UC_X86_REG_EDI,
                               UC_X86_REG_EIP, UC_X86_REG_ESI, UC_X86_REG_ESP)

import emu

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x411D40
CALL_LIMIT = 10000
SP_TOP = emu.STACK + emu.STACK_SIZE - 0x1000     # where emu.Emu.call starts
ARG_WORDS = 2                                  # RET 8 at 0x411d8f
ENTRY_ESP = SP_TOP - 4 * (1 + ARG_WORDS)        # ESP at the first instruction
JUNK = {"ebx": 0x88888888, "esi": 0x99999999, "edi": 0xAAAAAAAA}

# (flag bit of the low byte of arg2, shift of the value bit, global), in code order
BRANCHES = (
    (0x1, 0, 0x7784C4),      # "Debug Memory"
    (0x8, 3, 0x7788CC),      # the 0xee fill switch
    (0x4, 2, 0x776CBC),      # "Protect Memory"
    (0x2, 1, 0x7784C0),
)
NEIGHBOURS = (0x7784B8, 0x7784BC, 0x7784C8, 0x776CB8, 0x776CC0, 0x7788C8, 0x7788D0)


def sentinels():
    out = {}
    for _, _, addr in BRANCHES:
        out[addr] = 0xBEEF0000 + (addr & 0xFFFF)
    for addr in NEIGHBOURS:
        out[addr] = 0x5A5A0000 + (addr & 0xFFFF)
    return out


SENTINELS = sentinels()
WATCHED = tuple(sorted(set(SENTINELS)))


def fixed_cases():
    """(value, flags).  The four flag bits are the domain: flags 0..15 with an
    all-ones value, each single value bit with flags 0xf, both extremes of the
    value, and the flags words whose upper bits must be ignored."""
    return [
        (0x00000000, 0x00),         # no flag: no store
        (0x12345678, 0x00),
        (0x00000000, 0x0F),         # every flag, every stored bit 0
        (0xFFFFFFFF, 0x00),
    ] + [
        (0xFFFFFFFF, flags) for flags in range(0x01, 0x10)      # 1..15, all ones
    ] + [
        (0x00000001, 0x0F),         # one value bit per shift: bit 0
        (0x00000002, 0x0F),         # bit 1
        (0x00000004, 0x0F),         # bit 2
        (0x00000008, 0x0F),         # bit 3
        (0x00000038, 0x0F),         # bits 3..5: the shift-3 store must mask to one bit
        (0x7FFFFFFF, 0x0F),
        (0x80000000, 0x0F),
        (0xFFFFFFFF, 0xF0),         # the upper nibble: ignored
        (0xFFFFFFFF, 0x10),         # bit 4: not one of the four tests
        (0xFFFFFFFF, 0x101),        # low byte 0x01: only the first store
        (0x55555555, 0x12340001),   # junk in the upper argument bytes
    ]


def random_case(rng):
    value = rng.choice([
        rng.getrandbits(32),
        rng.getrandbits(8),
        rng.choice([0, 1, 2, 4, 8, 0x7FFFFFFF, 0x80000000, 0xFFFFFFFF]),
    ])
    flags = rng.choice([
        rng.randrange(0, 16),
        rng.getrandbits(8),
        rng.getrandbits(32),
        rng.randrange(0x10, 0x100),          # upper bits only
    ])
    return (value & 0xFFFFFFFF, flags & 0xFFFFFFFF)


def model(case, mutation=None):
    """What FUN_00411D40 should do, from its disassembly.  The expectation is
    built from the inputs only, never from the run."""
    value, flags = case
    low_byte = flags & 0xFF                          # MOV CL,[EBP+0xc]
    state = dict(SENTINELS)
    for flag_bit, shift, addr in BRANCHES:
        mask = flag_bit
        if mutation == "bit0_tests_0x10" and flag_bit == 0x1:
            mask = 0x10                              # bug: the sibling's test constant
        store = (low_byte & mask) != 0
        if mutation == "store_always":
            store = True                             # bug: the JZ never skips
        elif mutation == "store_never":
            store = False                            # bug: no store runs
        used_shift, used_addr = shift, addr
        if mutation == "bit3_shift_2" and flag_bit == 0x8:
            used_shift = 2                           # bug: the shift of the bit-2 branch
        elif mutation == "bit1_shift_0" and flag_bit == 0x2:
            used_shift = 0                           # bug: the shift of the bit-0 branch
        elif mutation == "bit0_wrong_global" and flag_bit == 0x1:
            used_addr = 0x7784C0                     # bug: the sibling's global
        if store:
            if mutation == "mask_full_byte":
                bit = (value >> used_shift) & 0xFF   # bug: no AND 1
            else:
                bit = (value >> used_shift) & 1
            state[used_addr] = bit
    returned = value & 0xFFFFFFFF
    if low_byte & 0x2:
        returned = (value >> 1) & 1                  # SHR EAX,1; AND EAX,1
    if mutation == "return_zero":
        returned = 0                                 # bug: no value
    elif mutation == "return_v_only":
        returned = value & 0xFFFFFFFF                # bug: the bit-1 branch's EAX lost
    elif mutation == "return_bit1_only":
        returned = (value >> 1) & 1                   # bug: the value replaced always
    esp = ENTRY_ESP + 4 + 4 * ARG_WORDS
    if mutation == "frame_not_popped":
        esp = ENTRY_ESP                              # bug: no POP EBP, no RET 8
    elif mutation == "ret_no_cleanup":
        esp = ENTRY_ESP + 4                          # bug: a plain RET
    globals_out = {addr: state[addr] for addr in WATCHED}
    slots_out = (value & 0xFFFFFFFF, flags & 0xFFFFFFFF)
    if mutation == "arg_slot_written":
        slots_out = (value & 0xFFFFFFFF, 0)          # bug: claims the flags slot changed
    elif mutation == "neighbour_clobbered":
        globals_out[0x7784BC] ^= 0x55555555          # bug: claims a stray write below
    return {
        "globals": globals_out,
        "slots": slots_out,
        "returned": returned,
        "ebx": JUNK["ebx"],
        "esi": JUNK["esi"],
        "edi": JUNK["edi"],
        "esp": esp,
    }


MUTATIONS = (
    "bit0_tests_0x10", "store_always", "store_never", "bit3_shift_2",
    "bit1_shift_0", "bit0_wrong_global", "mask_full_byte", "return_zero",
    "return_v_only", "return_bit1_only", "arg_slot_written",
    "neighbour_clobbered", "frame_not_popped", "ret_no_cleanup",
)

KEYS = ("globals", "slots", "returned", "ebx", "esi", "edi", "esp")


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


class Rig:
    """One emulator; every case rewrites the sentinels of the watched dwords."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)

    def run(self, value, flags):
        machine = self.machine
        for addr in WATCHED:
            machine.w32(addr, SENTINELS[addr])
        machine.call(FUNC, value & 0xFFFFFFFF, flags & 0xFFFFFFFF,
                     regs=dict(JUNK), limit=CALL_LIMIT)
        return {
            "globals": {addr: machine.r32(addr) for addr in WATCHED},
            "slots": (machine.r32(ENTRY_ESP + 4), machine.r32(ENTRY_ESP + 8)),
            "returned": machine.mu.reg_read(UC_X86_REG_EAX),
            "ebx": machine.mu.reg_read(UC_X86_REG_EBX),
            "esi": machine.mu.reg_read(UC_X86_REG_ESI),
            "edi": machine.mu.reg_read(UC_X86_REG_EDI),
            "esp": machine.mu.reg_read(UC_X86_REG_ESP),
            "eip": machine.mu.reg_read(UC_X86_REG_EIP),
        }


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
    print(f"ok: {max(args.count, len(fixed_cases()))} cases for FUN_{FUNC:08x} (debug_mem_flags)")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(rig, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught FUN_{FUNC:08x}.{mutation}: {caught[:140]}")


if __name__ == "__main__":
    main()