# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_004f8810 (tile_block_blit) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python tile_block_blit.py --exe /path/to/game.exe --mutation-check

# gaps-runs: FUN_004f8810

FUN_004f8810 (0x004f8810..0x004f883e, 49 bytes) takes the block in ECX and a
shade byte on the stack (ret 4). It computes the table
0x7d2348 + ((shade & 0xff) >> 3) * 0x100. When bit 2 of the byte at block
+0x08 is set it calls tile_rle_blit_a (FUN_004f6f60) with ECX = [block+0x10],
EDX unchanged, and the stack arguments table and 0xf; otherwise it calls
FUN_004f69b0 with ECX = [block+0x10], EDX unchanged and the stack argument
table. It returns the callee's EAX.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX
GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
LIMIT = 2000


FUNC = 0x004F8810
RLE_BLIT = 0x004F6F60
PLAIN_BLIT = 0x004F69B0
TABLE = 0x007D2348


class Rig:
    def __init__(self, machine, data, r1, r2):
        self.reset(data, r1, r2)
        machine.hook(RLE_BLIT, self._on_rle, 2)
        machine.hook(PLAIN_BLIT, self._on_plain, 1)

    def reset(self, data, r1, r2):
        self.calls = []
        self.data = data
        self.r1 = r1
        self.r2 = r2

    def _on_rle(self, e):
        ecx = e.mu.reg_read(UC_X86_REG_ECX)
        self.calls.append(("rle", "data" if ecx == self.data else ecx, e.mu.reg_read(UC_X86_REG_EDX), e.arg(0), e.arg(1)))
        return self.r1

    def _on_plain(self, e):
        ecx = e.mu.reg_read(UC_X86_REG_ECX)
        self.calls.append(("plain", "data" if ecx == self.data else ecx, e.mu.reg_read(UC_X86_REG_EDX), e.arg(0)))
        return self.r2


def run_case(machine, case):
    block = machine.alloc(0x20)
    data = machine.alloc(0x40)
    machine.mu.mem_write(block + 8, bytes([case["flags"]]))
    machine.w32(block + 0x10, data)
    rig = getattr(machine, "_oracle_rig", None)
    if rig is None:
        rig = Rig(machine, data, case["r1"], case["r2"])
        machine._oracle_rig = rig
    else:
        rig.reset(data, case["r1"], case["r2"])
    eax = machine.call(FUNC, case["shade"], ecx=block, edx=case["edx"], limit=LIMIT, require_return=True)
    return eax, rig.calls


def model(case, shift=3, stride_shift=8, mask=0x04, flag_off_bit=True, f_arg=0xF):
    shade = case["shade"] & 0xFFFFFFFF
    table = (TABLE + (((shade & 0xFF) >> shift) << stride_shift)) & 0xFFFFFFFF
    if flag_off_bit:
        rle = bool(case["flags"] & mask)
    else:
        rle = True
    if rle:
        return case["r1"], [("rle", "data", case["edx"], table, f_arg)]
    return case["r2"], [("plain", "data", case["edx"], table)]


def predict(case):
    return model(case)


def mutated_predict(name, case):
    if name == "stride_40":
        return model(case, stride_shift=6)
    if name == "shift_2":
        return model(case, shift=2)
    if name == "flag_bit_1":
        return model(case, mask=0x02)
    if name == "flag_bit_3":
        return model(case, mask=0x08)
    if name == "always_rle":
        return model(case, flag_off_bit=False)
    if name == "rle_arg_e":
        return model(case, f_arg=0xE)
    if name == "shade_not_masked":
        shade = case["shade"] & 0xFFFFFFFF
        table = (TABLE + ((shade >> 3) << 8)) & 0xFFFFFFFF
        ret, calls = model(case)
        c = list(calls[0])
        c[3] = table
        return ret, [tuple(c)]
    raise ValueError(name)


MUTATIONS = {
    "stride_40": "table stride 0x40 instead of 0x100",
    "shift_2": "shade shifted by 2 instead of 3",
    "flag_bit_1": "flag bit 1 tested instead of bit 2",
    "flag_bit_3": "flag bit 3 tested instead of bit 2",
    "always_rle": "tile_rle_blit_a used whatever the flag",
    "rle_arg_e": "tile_rle_blit_a given 0xe instead of 0xf",
    "shade_not_masked": "shade not masked to its low byte",
}

FIXED_CASES = [
    {"shade": 0x18, "flags": 0x04, "edx": 0x1111, "r1": 1, "r2": 2},
    {"shade": 0x18, "flags": 0x00, "edx": 0x2222, "r1": 3, "r2": 4},
    {"shade": 0xFF, "flags": 0x02, "edx": 0x3333, "r1": 5, "r2": 6},
    {"shade": 0x07, "flags": 0x08, "edx": 0x4444, "r1": 7, "r2": 8},
    {"shade": 0x1234AB, "flags": 0x05, "edx": 0x5555, "r1": 9, "r2": 10},
    {"shade": 0x40, "flags": 0xFC, "edx": 0x6666, "r1": 11, "r2": 12},
]


def make_case(rng):
    return {
        "shade": rng.choice([rng.randrange(256), rng.randrange(1 << 32)]),
        "flags": rng.randrange(256),
        "edx": rng.randrange(1 << 32),
        "r1": rng.randrange(1 << 32),
        "r2": rng.randrange(1 << 32),
    }


def sha256(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", default=os.environ.get("D2_GAME_EXE", ""))
    ap.add_argument("--count", type=int, default=30)
    ap.add_argument("--seed", type=int, default=530)
    ap.add_argument("--mutation-check", action="store_true")
    args = ap.parse_args()
    if not args.exe or not Path(args.exe).is_file():
        raise SystemExit("pass --exe /path/to/Game.exe")
    if sha256(args.exe) != GAME_SHA256:
        raise SystemExit("unexpected Game.exe sha256")

    rng = random.Random(args.seed)
    cases = list(FIXED_CASES)
    while len(cases) < args.count:
        cases.append(make_case(rng))

    machine = emu.Emu(args.exe)
    results = []
    fails = []
    for idx, case in enumerate(cases):
        actual = run_case(machine, case)
        results.append(actual)
        exp = predict(case)
        if actual != exp:
            fails.append(f"case {idx}: got {actual!r} != exp {exp!r}")

    if args.mutation_check and not fails:
        for mname, desc in MUTATIONS.items():
            if not any(mutated_predict(mname, c) != a for c, a in zip(cases, results, strict=True)):
                fails.append(f"mutant escaped: {mname} ({desc})")

    if fails:
        for line in fails:
            print("FAIL:", line)
        raise SystemExit(1)
    print(f"PASS: tile_block_blit ({len(cases)} cases, {len(MUTATIONS)} mutants)")


if __name__ == "__main__":
    main()
