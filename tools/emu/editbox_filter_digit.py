# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_004fe770 (editbox_filter_digit) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python editbox_filter_digit.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 004fe770

FUN_004fe770 tests the first byte of a string against the ASCII digit range
and returns 1 for '0'..'9', else 0. Stdcall `ret 0xc` (three stack arguments);
it reads only its third one ([ebp+0x10]) as a pointer and compares that single
byte, so the rest of the buffer is never touched: it stays byte-identical. The
function returns through a real `ret 0xc`. It has no direct caller: two data
references pass it to editbox_set_filter (FUN_004fdad0) for the create-game
numeric boxes DAT_00798c38 (MAX_PLAYER) and DAT_00798c3c (level difference),
both in FUN_00445ff0 at 0x446221 and 0x446296 (XrefsTo + byte scan, measured
2026-12-04).

The input domain is one byte, so the fixed cases enumerate all 256 values
before any random case; '0' (0x30) and '9' (0x39) sit exactly on the compared
bounds. Random cases fill the whole watched region with varied bytes to catch
stray writes past the first byte, and each must reach the return: EIP is
checked against RET_MAGIC rather than relying on the budget expiring.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
ADDR = 0x4FE770
GUARD = 32             # guard bytes on both sides, so a stray store is visible
TEXT = 48              # watched text buffer: the byte under test plus its neighbours

LIMIT = 10_000


def model(byte_value, mutation=None):
    """The return value FUN_004fe770 must give for one first byte."""
    v = byte_value & 0xFF
    if mutation == "low_exclusive":
        return int(v > 0x30 and v < 0x39)                 # bug: '0' and '9' rejected
    if mutation == "high_off_by_one":
        return int(0x30 <= v <= 0x38)                     # bug: '9' rejected
    if mutation == "always_zero":
        return 0                                          # bug: the range test never runs
    return int(0x30 <= v <= 0x39)


def fixed_cases():
    """Every byte value, so both compared bounds are hit inclusively."""
    return list(range(256))


def random_cases(rng, n):
    """Random regions: the first byte still decides, the tail is there to be
    left untouched."""
    cases = []
    for _ in range(n):
        lead = rng.getrandbits(8)
        rest = bytes(rng.getrandbits(8) for _ in range(TEXT - 1))
        cases.append((lead, rest))
    return cases


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--count", type=int, default=len(fixed_cases()) + 200)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    fixed = fixed_cases()
    if args.count < len(fixed) + 1:
        raise SystemExit(f"--count must be at least {len(fixed) + 1} ({len(fixed)} fixed cases plus one random)")
    exe = args.exe
    if exe is None:
        env = os.environ.get("D2_GAME_EXE")
        exe = Path(env) if env else Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != GAME_SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")

    machine = emu.Emu(str(exe))
    layout = GUARD + TEXT + GUARD
    text_off = GUARD

    def run_case(region):
        base = machine.alloc(layout)
        machine.mu.mem_write(base, region)
        got_ret = machine.call(ADDR, 0x12345678, 0x9ABCDEF0, base + text_off, limit=LIMIT)
        eip_after = machine.mu.reg_read(emu.UC_X86_REG_EIP)
        if eip_after != emu.RET_MAGIC:      # the stdcall ret 0xc unwound to a real return
            raise SystemExit(f"did not return (EIP {eip_after:#x}, got eax {got_ret:#x})")
        return got_ret & 0xFFFFFFFF, machine.read(base, layout), region

    def check(mutation):
        for number, case in enumerate(cases):
            if isinstance(case, int):               # a fixed byte value gets a pattern tail
                lead = case
                rest = bytes((i * 53 + 7) & 0xFF for i in range(TEXT - 1))
            else:
                lead, rest = case                   # a random region decides its own tail
            region = bytearray(GUARD * 2 + TEXT)
            region[:GUARD] = b"\xa5" * GUARD                                  # guards
            region[text_off:text_off + TEXT] = bytes([lead]) + rest
            region[GUARD + TEXT:] = b"\x00" * GUARD
            got_ret, got_mem, seed_region = run_case(bytes(region))
            want_ret = model(lead, mutation)
            if got_ret != want_ret:
                raise SystemExit(f"{tag(mutation)} case {number}: got eax {got_ret:#x}, want {want_ret!r}")
            if got_mem != bytes(region):      # only the first byte is read, nothing else changes
                bad = next(k for k in range(layout) if got_mem[k] != region[k])
                raise SystemExit(
                    f"{tag(mutation)} case {number}: memory differs at offset {bad} "
                    f"(want {layout} bytes, byte {bad}: got 0x{got_mem[bad]:02x} want 0x{region[bad]:02x})")

    def tag(mutation):
        return "" if mutation is None else f"mutation {mutation}"

    rng = random.Random(args.seed)
    cases = fixed + random_cases(rng, args.count - len(fixed))
    check(None)
    print(f"ok: {len(cases)} cases of FUN_004fe770 (editbox_filter_digit)")
    if args.mutation_check:
        for mutation in ("low_exclusive", "high_off_by_one", "always_zero"):
            try:
                check(mutation)
            except SystemExit as err:
                print(f"caught {mutation}: {err}")
            else:
                raise SystemExit(f"FAIL mutation {mutation} not caught")


if __name__ == "__main__":
    main()