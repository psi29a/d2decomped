# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify the SOURCE/SBMP.CPP byte walker FUN_006c7790 in stock game.exe 1.14d.

Run: cd tools/emu && .venv/bin/python sbmp_byte_walk.py --exe /path/to/game.exe --mutation-check

# gaps-runs: FUN_006c7790

FUN_006c7790 (register args, `ret 0`): EAX = an initial offset, EDX = a base
pointer, ESI = a stride.  It reads the byte at `EDX + EAX`; while that byte is
non-zero and its top two bits are `10` (`byte & 0xC0 == 0x80`), it adds ESI to
EAX and repeats; it also stops when EAX is not positive (signed test).  It
returns the final EAX and writes nothing.  Two callers: FUN_006c77b0 (ESI = -1)
and FUN_006c77d0 (ESI = +1, offset + 1).  The oracle runs game.exe's own code
and compares EAX with a model written from the disassembly.  `--mutation-check`
plants one defect at a time in the model and requires each of them to be caught.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
ADDR = 0x6C7790
BUF_SIZE = 512
M32 = 0xFFFFFFFF


def s32(v):
    v &= M32
    return v - 0x100000000 if v >= 0x80000000 else v


def want(machine, base, offset, stride, mutation):
    """The model for FUN_006c7790, with an optional planted defect.

    Reads bytes from the emu at `base + eax` exactly as the disassembly does
    (`mov cl, byte ptr [edx + eax]`).  Returns the final EAX.
    """
    eax = offset & M32
    while True:
        # `test eax, eax; jle`: stop when EAX is not positive (signed)
        if s32(eax) <= 0:
            return eax
        # `mov cl, byte ptr [edx + eax]; test cl, cl; je`
        pos = base + eax
        b = 0
        if base <= pos < base + BUF_SIZE:
            b = machine.read(pos, 1)[0]
        if b == 0:
            return eax
        mask_ok = (b & 0xC0) == 0x80
        if mutation == "wrong_mask":
            mask_ok = (b & 0xC0) == 0x40              # bug: wrong top-two-bits test
        elif mutation == "always_continue":
            mask_ok = True                            # bug: ignores the mask test
        if not mask_ok:
            return eax
        if mutation == "wrong_step":
            eax += stride * 2                         # bug: double stride
        else:
            eax += stride
    # no fallthrough


def _case(offset, stride, posbytes):
    """A case: (offset, stride, {buffer-relative pos: byte})."""
    return (offset, stride, posbytes)


def fixed_cases():
    # The buffer defaults to 0; only the listed bytes are written.  Each pins a
    # known value so a mutant has something to differ from.  A mask-failing
    # non-zero byte (0x40) sits at an odd stride-index so `wrong_step` (double
    # stride) skips it and lands on the following zero.
    return [
        _case(0, 1, {}),                              # jle: offset 0 -> return 0
        _case(-7, 2, {}),                             # jle: negative -> return -7
        _case(0x80000000, 1, {}),                     # jle: sign bit set
        _case(60, 1, {60: 0x80, 61: 0x80, 62: 0x80, 63: 0x40}),   # correct -> 63
        _case(60, -1, {60: 0x80, 59: 0x80, 58: 0x80, 57: 0x40}),  # correct -> 57
        _case(60, 2, {60: 0x80, 62: 0x80, 64: 0x80, 66: 0x40}),   # correct -> 66
        _case(60, -2, {60: 0x80, 58: 0x80, 56: 0x80, 54: 0x40}),  # correct -> 54
    ]


def random_cases(rng, n):
    out = []
    for _ in range(n):
        offset = rng.randint(50, 400)
        stride = rng.choice([-3, -2, -1, 1, 2, 3])
        # 0x80 (mask-pass) at stride-indexes 0,1,2; a mask-failing non-zero
        # byte 0x40 at index 3 (odd); index 4 is the buffer's default zero.
        posbytes = {}
        for i in range(3):
            pos = offset + i * stride
            if 0 <= pos < BUF_SIZE:
                posbytes[pos] = 0x80
        pos4 = offset + 3 * stride
        if 0 <= pos4 < BUF_SIZE:
            posbytes[pos4] = 0x40
        out.append((offset, stride, posbytes))
    return out


def check_case(machine, offset, stride, posbytes, mutation):
    """Write the buffer, run the function, and return (got, want)."""
    base = machine.alloc(BUF_SIZE)
    for pos, byte in posbytes.items():
        # one byte: a dword write would clobber neighbouring stride positions
        machine.mu.mem_write(base + pos, bytes([byte & 0xFF]))
    got = machine.call(ADDR, regs={"eax": offset & M32, "edx": base,
                                   "esi": stride & M32}, limit=100_000)
    return got, want(machine, base, offset, stride, mutation)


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

    for number, (offset, stride, posbytes) in enumerate(cases):
        got, want = check_case(machine, offset, stride, posbytes, None)
        if got != want:
            raise SystemExit(
                f"case {number} FUN_{ADDR:08x} offset={offset:#x} "
                f"stride={stride:#x} got={got:#010x} want={want:#010x}")
    print(f"ok: {args.count} cases of the SOURCE/SBMP.CPP byte walker "
          f"FUN_{ADDR:08x}")
    if args.mutation_check:
        for mutation in ("wrong_mask", "always_continue", "wrong_step"):
            first_bad = None
            for number, (offset, stride, posbytes) in enumerate(cases):
                got, want = check_case(machine, offset, stride, posbytes, mutation)
                if got != want:
                    first_bad = (number, offset, stride, got, want)
                    break
            if first_bad is None:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            number, offset, stride, got, want = first_bad
            print(
                f"caught {mutation}: case {number} offset={offset:#x} "
                f"stride={stride:#x} got={got:#010x} want={want:#010x}")


if __name__ == "__main__":
    main()
