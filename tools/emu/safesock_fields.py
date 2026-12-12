# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify the Src/Safesock.cpp field-extractor FUN_0040e0b0 in stock game.exe 1.14d.

    uv run python safesock_fields.py

FUN_0040e0b0 (stdcall, `ret 0x4`): this = ECX (a connection struct), EDX and
the one stack argument are two out-pointers.  It stores `[this+0x30]` into
`*EDX` and `[this+0x34]` into `*arg`, then returns 1.  No side effects beyond
the two writes.  Two callers (`FUN_0044a070` at 0x44a0d3 and `FUN_006bc3a0`
at 0x6bc48f) use it to pull the safe-socket's last-packet and timestamp fields
out of the connection struct.  The oracle runs game.exe's own code and compares
EAX and the two written words with a model written from the disassembly.
`--mutation-check` plants one defect at a time in the model and requires each
of them to be caught.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_EIP, UC_X86_REG_ESP

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
ADDR = 0x40E0B0
M32 = 0xFFFFFFFF


def want(v30, v34, mutation):
    """The model for FUN_0040e0b0, with an optional planted defect.

    Returns (ret, out1, out2) — the expected return and the two written words.
    """
    # correct: ret 1, out1 = [this+0x30], out2 = [this+0x34]
    ret, out1, out2 = 1, v30, v34
    if mutation == "wrong_offset_1":
        out1 = (v30 + 1) & M32                 # bug: reads +0x31
    elif mutation == "wrong_offset_2":
        out2 = (v34 + 1) & M32                 # bug: reads +0x35
    elif mutation == "swap_out":
        out1, out2 = out2, out1                # bug: writes each field to the wrong pointer
    elif mutation == "no_write_1":
        out1 = 0                               # bug: does not write out1 (stays 0)
    elif mutation == "no_write_2":
        out2 = 0                               # bug: does not write out2 (stays 0)
    elif mutation == "ret_zero":
        ret = 0                                # bug: returns 0
    elif mutation == "ret_plus_one":
        ret = 2                                # bug: returns 2
    return ret, out1, out2


def check_case(machine, v30, v34, mutation):
    """Allocate the struct and two out-pointers, call FUN_0040e0b0, compare."""
    this = machine.alloc(0x40)
    machine.w32(this + 0x30, v30)
    machine.w32(this + 0x34, v34)
    out1 = machine.alloc(4)
    out2 = machine.alloc(4)
    sp_before = emu.STACK + emu.STACK_SIZE - 0x1000   # where call() starts its frame
    got_ret = machine.call(ADDR, out2, ecx=this, edx=out1, limit=100_000)
    eip = machine.mu.reg_read(UC_X86_REG_EIP)
    esp = machine.mu.reg_read(UC_X86_REG_ESP)
    if eip != emu.RET_MAGIC or esp != sp_before:     # ret 0x4 over the one stack word
        raise SystemExit(f"FUN_{ADDR:08x} did not return as ret 0x4: "
                         f"eip={eip:08x} esp={esp:08x}, expected {sp_before:08x}")
    return (got_ret, machine.r32(out1), machine.r32(out2)), want(v30, v34, mutation)


def fixed_cases():
    return [
        (0x12345678, 0xdeadbeef),
        (0, 0),
        (M32, M32),
        (0x80000000, 0x80000000),
        (1, 2),
    ]


def random_cases(rng, n):
    return [(rng.getrandbits(32), rng.getrandbits(32)) for _ in range(n)]


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--count", type=int, default=1000)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count <= 0:
        raise SystemExit("--count must be greater than 0")
    exe = args.exe
    if exe is None:
        env = os.environ.get("D2_GAME_EXE")
        exe = Path(env) if env else Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != GAME_SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")

    machine = emu.Emu(str(exe))
    rng = random.Random(args.seed)
    cases = fixed_cases() + random_cases(rng, args.count - len(fixed_cases()))

    for number, (v30, v34) in enumerate(cases):
        got, want = check_case(machine, v30, v34, None)
        if got != want:
            raise SystemExit(
                f"case {number} FUN_{ADDR:08x} v30={v30:#x} v34={v34:#x} "
                f"got={got} want={want}")
    print(f"ok: {args.count} cases of the Src/Safesock.cpp field extractor "
          f"FUN_{ADDR:08x}")
    if args.mutation_check:
        for mutation in (
            "wrong_offset_1", "wrong_offset_2", "swap_out",
            "no_write_1", "no_write_2", "ret_zero", "ret_plus_one"):
            first_bad = None
            for number, (v30, v34) in enumerate(cases):
                got, want = check_case(machine, v30, v34, mutation)
                if got != want:
                    first_bad = (number, v30, v34, got, want)
                    break
            if first_bad is None:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            number, v30, v34, got, want = first_bad
            print(
                f"caught {mutation}: case {number} v30={v30:#x} v34={v34:#x} "
                f"got={got} want={want}")

if __name__ == "__main__":
    main()
