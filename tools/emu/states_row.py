# SPDX-License-Identifier: GPL-3.0-or-later
"""FUN_00452040 of game.exe 1.14d, the States table row getter, against a
model written from its disassembly.

Run: cd tools/emu && .venv/bin/python states_row.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_00452040

`FUN_00452040` (`0x452040..0x452065`, 37 bytes, GAME/Record.cpp,
`Disasm 0x452040 0x452065`, 2026-12-16):

    00452040  TEST ECX,ECX                    ; the state id, signed
    00452042  JL 0x00452062                   ; below 0 -> 0
    00452044  MOV EAX,dword ptr [0x00744304]  ; the DATATBLS tables struct
    00452049  CMP ECX,dword ptr [EAX + 0xc4]  ; vs the States.txt count
    0045204f  JGE 0x00452062                  ; at or above it -> 0
    00452051  MOV EAX,dword ptr [EAX + 0xbc]  ; the states row block
    00452057  MOV EDX,ECX
    00452059  SHL EDX,0x4                     ; id * 16
    0045205c  SUB EDX,ECX                     ; id * 15
    0045205e  LEA EAX,[EAX + EDX*0x4]         ; + id * 60 (0x3c, the row size)
    00452061  RET
    00452062  XOR EAX,EAX
    00452064  RET

So `states_row` (names.tsv): the row pointer `[0x744304]+0xbc + id * 0x3c`
for `0 <= id < [0x744304]+0xc4` (signed), 0 outside that; the same shape as
`monstats_row` (0x451f80) and `skill_row` (0x45c4b0), no assert. The slot map
in datatbls.md gives `+0xbc` = states; skills.md gives the count at `+0xc4`.
`XrefsTo 0x452040` (2026-12-16) lists three calls: `FUN_00625a70` at
0x625b13 (the state bit set and clear in the unit's state words),
`FUN_00453470` at 0x453535 and `FUN_0056d790` at 0x56d7d6 (the srvactivefunc
runner of state event 5, skills.md). d2d cites the first and the last
(components/game/gamedata/gamedata.cpp:78, components/game/ai/units.hpp:479,
components/game/fight/states.cpp:480) and reads the row fields itself.

The rig runs the function stock on a fake tables struct (an alloc'd block with
the row base at +0xbc, the count at +0xc4 and distinct decoy dwords beside
them), points `0x744304` at it over a decoy-filled neighborhood, and compares
the returned `EAX` and the two memory images against the model. The fixed
cases put a wrapping in-range id (0x2AAAAAAB * 60 passes 2^32), id -1,
id == count and a negative count in; each mutant is caught there.
`--mutation-check` plants defects in the model: dropping the negative check,
an unsigned bound compare, an off-by-one bound, a 16-byte stride, no 32-bit
wrap, the wrong base or count slot, or a write into the struct.
"""
import argparse
import hashlib
import os
import random
import struct
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_EIP, UC_X86_REG_ESP

import emu

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x452040
TABLES_GLOBAL, GLOBAL_BASE, GLOBAL_SIZE = 0x744304, 0x744300, 0x10
BASE_OFF, COUNT_OFF = 0xBC, 0xC4
STRUCT_SIZE = 0xD0
NAME = "states_row"

MUTATIONS = ("neg_check_missing",      # the model drops the id < 0 check
             "bound_unsigned",         # the model compares the bound unsigned
             "bound_off_by_one",       # the model allows id == count
             "stride_16",              # the model steps 16 instead of 60
             "no_wrap",                # the model adds past 32 bits
             "base_slot_wrong",        # the model reads the decoy at +0xb8
             "count_slot_wrong",       # the model reads the decoy at +0xc0
             "struct_field_written")   # the model expects the base field zeroed


def pattern(size, seed):
    return bytes((((i * 7 + seed) & 0x7F) | 0x80) for i in range(size))


def fixed_cases():
    return [
        {"n": 0x2AAAAAAB, "base": 0x20001000, "count": 0x7FFFFFFF,
         "decoys": {0xB8: 0x11111111, 0xC0: 0x22222222}, "tag": 3},
        {"n": 0xFFFFFFFF, "base": 0x20002000, "count": 8,
         "decoys": {0xB8: 0x12121212, 0xC0: 0x23232323}, "tag": 5},
        {"n": 8, "base": 0x20003000, "count": 8,
         "decoys": {0xB8: 0x13131313, 0xC0: 0x24242424}, "tag": 7},
        {"n": 0, "base": 0x20004000, "count": 0xFFFFFFFD,
         "decoys": {0xB8: 0x14141414, 0xC0: 0x25252525}, "tag": 11},
    ]


def random_case(rng):
    return {"n": rng.randrange(1 << 32),
            "base": rng.randrange(0x20000000, 0x21000000),
            "count": rng.randrange(1 << 32),
            "decoys": {0xB8: rng.randrange(1 << 32), 0xC0: rng.randrange(1 << 32)},
            "tag": rng.randrange(1 << 20)}


def seed_struct(case):
    data = bytearray(pattern(STRUCT_SIZE, case["tag"]))
    for off, value in case["decoys"].items():
        struct.pack_into("<I", data, off, value & 0xFFFFFFFF)
    struct.pack_into("<I", data, BASE_OFF, case["base"] & 0xFFFFFFFF)
    struct.pack_into("<I", data, COUNT_OFF, case["count"] & 0xFFFFFFFF)
    return bytes(data)


def seed_global(case, struct_addr):
    data = bytearray(pattern(GLOBAL_SIZE, case["tag"] + 0x100))
    struct.pack_into("<I", data, TABLES_GLOBAL - GLOBAL_BASE, struct_addr)
    return bytes(data)


class Rig:
    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        self.struct = self.machine.alloc(STRUCT_SIZE)

    def run_case(self, case):
        machine = self.machine
        machine.mu.mem_write(self.struct, seed_struct(case))
        machine.mu.mem_write(GLOBAL_BASE, seed_global(case, self.struct))
        eax = machine.call(FUNC, ecx=case["n"] & 0xFFFFFFFF, limit=1_000_000)
        if machine.mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
            raise SystemExit(f"FUN_{FUNC:08x} did not return within the budget")
        base = emu.STACK + emu.STACK_SIZE - 0x1000
        if machine.mu.reg_read(UC_X86_REG_ESP) != base:
            raise SystemExit(f"FUN_{FUNC:08x} left the wrong ESP")
        image = {self.struct: machine.read(self.struct, STRUCT_SIZE),
                 GLOBAL_BASE: machine.read(GLOBAL_BASE, GLOBAL_SIZE)}
        return {"eax": eax, "image": image}


def expected(case, mutation, struct_addr):
    n = case["n"] & 0xFFFFFFFF
    ns = n - (1 << 32) if n >= (1 << 31) else n
    raw_count = case["decoys"][0xC0] if mutation == "count_slot_wrong" else case["count"]
    count = raw_count & 0xFFFFFFFF
    cs = count - (1 << 32) if count >= (1 << 31) else count
    below = ns < 0 and mutation != "neg_check_missing"
    if mutation == "bound_unsigned":
        above = n >= count
    elif mutation == "bound_off_by_one":
        above = ns > cs
    else:
        above = ns >= cs
    read_base = case["decoys"][0xB8] if mutation == "base_slot_wrong" else case["base"]
    if below or above:
        value = 0
    elif mutation == "stride_16":
        value = (read_base + n * 16) & 0xFFFFFFFF
    elif mutation == "no_wrap":
        value = read_base + n * 60
    else:
        value = (read_base + n * 60) & 0xFFFFFFFF
    struct_image = bytearray(seed_struct(case))
    if mutation == "struct_field_written":
        struct_image[BASE_OFF:BASE_OFF + 4] = bytes(4)
    image = {struct_addr: bytes(struct_image),
             GLOBAL_BASE: seed_global(case, struct_addr)}
    return {"eax": value, "image": image}


def compare(rig, seed, count, mutation=None):
    """Runs the cases on game.exe and on the model; returns the first difference."""
    rng = random.Random(seed)
    fixed = fixed_cases()
    cases = list(fixed) + [random_case(rng) for _ in range(max(0, count - len(fixed)))]
    for number, case in enumerate(cases):
        got = rig.run_case(case)
        want = expected(case, mutation, rig.struct)
        if got["eax"] != want["eax"]:
            return (f"case {number} FUN_{FUNC:08x} n={case['n']:#x} count={case['count']:#x}: "
                    f"EAX {got['eax']:#x} != expected {want['eax']:#x}")
        for addr in sorted(want["image"]):
            got_bytes, want_bytes = got["image"][addr], want["image"][addr]
            if got_bytes != want_bytes:
                at = next(i for i in range(len(want_bytes)) if got_bytes[i] != want_bytes[i])
                return (f"case {number} FUN_{FUNC:08x}: memory {addr + at:#x} got "
                        f"{got_bytes[at]:#x} != expected {want_bytes[at]:#x} (region {addr:#x})")
    return None


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=20261216)
    parser.add_argument("--count", type=int, default=60)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count <= 0:
        raise SystemExit("--count must be greater than 0")
    exe = args.exe
    if exe is None:
        env = os.environ.get("D2_GAME_EXE")
        exe = Path(env) if env else Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")
    rig = Rig(str(exe))
    fixed = len(fixed_cases())
    difference = compare(rig, args.seed, args.count)
    if difference:
        raise SystemExit(f"FAIL {difference}")
    print(f"ok: {max(args.count, fixed)} cases for FUN_{FUNC:08x} {NAME} ({fixed} of them fixed)")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = compare(rig, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"mutant {mutation}: caught")
    print("mutation-check ok" if args.mutation_check else "done")


if __name__ == "__main__":
    main()
