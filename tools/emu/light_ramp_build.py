# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_004f7cc0 (light_ramp_build) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python light_ramp_build.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 004f7cc0

FUN_004f7cc0 is the startup builder of the tile light ramp table at
0x7ca320 (lighting.md: floor interpolation reads this ramp; the neighbouring
light table sits at 0x7d2348, tile_blit_iso_lit). It takes no arguments and has
no input domain: it fills exactly the 32 KiB region [0x7ca320, 0x7d2320) with
1024 rows of 32 bytes each (row j covers 0x7ca320 + j*32), never touching a
byte outside. For row j written as o = j // 32 and k = j % 32, byte i holds the
top nibble-ish value (v >> 24) of v = o * 0x1000000 + i * ((k - o) << 19), with
the game's own clamp above 0x1effffff to 0x1f000000. After each row the code
asserts that the running level equals the row counter, which is why a wrong
step would end in the fatal path instead of a table; the rows also give the
generator its shape (rows ramp from a fixed per-outer start toward the outer's
own level). The loop ends when the out pointer passes 0x7d231f. Callers: only
0x4f8dc0 calls it at startup, measured 2026-12-04.

The oracle writes a guard band plus a chosen fill over the region and calls the
function once per case (several distinct fills), requiring EIP to halt at
RET_MAGIC, the whole span equal to an independently computed table, and both
guard bands byte-identical to what was written, so any stray or missing write
inside or outside the span is visible. A repeat run over the finished table
must produce the same bytes (the function ignores what it finds). The expected
table comes only from the formula above, never from anything read back after
the call. `--mutation-check` plants one defect at a time in the model and
requires each to be caught by some case.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
ADDR = 0x4F7CC0
BASE = 0x7CA320           # start of the ramp table
SPAN = 0x8000             # bytes filled: [0x7ca320, 0x7d2320)
ROWS = SPAN // 32         # 1024 rows of 32 bytes
GUARD = 128               # guard band on each side, so a stray write is visible


def model_table(mutation):
    """The expected 32 KiB table, computed only from the case-free formula."""
    t = bytearray(SPAN)
    for j in range(ROWS):
        if mutation == "half_span":          # bug: only fills the first half of rows
            if j >= ROWS // 2:
                break
        o, k = j // 32, j % 32
        if mutation == "outer_role_swap":    # bug: starts and step roles of o/k swapped
            o, k = k, o
        start = (o << 24) & 0xFFFFFFFF
        if mutation == "step_sign_flip":     # bug: ramp direction reversed per row
            step = ((o - k) << 19) & 0xFFFFFFFF
        elif mutation == "step_shift_wrong":  # bug: shift 20 instead of 19
            step = ((k - o) << 20) & 0xFFFFFFFF
        else:
            step = ((k - o) << 19) & 0xFFFFFFFF
        for i in range(32):
            v = (start + i * step) & 0xFFFFFFFF
            if v > 0x1EFFFFFF:               # the clamp above 0x1effffff
                v = 0x1F000000
            t[j * 32 + i] = (v >> 24) & 0xFF
    return bytes(t)


MUTATIONS = (
    "step_sign_flip",     # rows ramp toward the wrong outer level
    "outer_role_swap",    # o and k swapped as row coordinates
    "step_shift_wrong",   # per-byte step shifted one place too far
    "half_span",          # only half of the table filled
)


def fixed_cases():
    """(name, fill): distinct fills; output must not depend on them."""
    return [
        ("fill_37_cycle", bytes([(x * 37 + 11) % 256 for x in range(GUARD + SPAN + GUARD)])),
        ("fill_zeroes", b"\x00" * (GUARD + SPAN + GUARD)),
        ("fill_ff", b"\xff" * (GUARD + SPAN + GUARD)),
        # the fill equal to the expected table itself: a rerun must be identical
        ("fill_previous_table", None),
    ]


def random_cases(rng, n):
    cases = []
    for _ in range(n):
        seed = rng.getrandbits(8)
        cases.append((f"random_fill_{seed}", bytes([seed]) if seed == 0 else
                     bytes([(x * rng.randrange(3, 251) + seed) % 256
                             for x in range(GUARD + SPAN + GUARD)])))
    return cases


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--count", type=int, default=20)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count <= 0:
        raise SystemExit("--count must be greater than 0")
    minimum = len(fixed_cases()) + 1         # every accepted --count adds >= 1 random case
    if args.count < minimum:
        raise SystemExit(f"--count must be at least {minimum} (fixed cases plus one random case)")
    exe = args.exe
    if exe is None:
        env = os.environ.get("D2_GAME_EXE")
        exe = Path(env) if env else Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != GAME_SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")

    machine = emu.Emu(str(exe))
    rng = random.Random(args.seed)
    want_table = model_table(None)
    cases = fixed_cases() + random_cases(rng, args.count - len(fixed_cases()))
    saved_region = machine.read(BASE - GUARD, GUARD + SPAN + GUARD)   # restored after every case

    def run_case(fill):
        """Write the guards+fill, call once, restore; return the observed table."""
        try:
            data = bytearray(GUARD * 2 + SPAN)
            for i in range(GUARD):           # distinct guard patterns make a stray write obvious
                data[i] = (i * 13 + 7) % 256
                data[-GUARD + i] = (i * 29 + 101) % 256
            middle = want_table if fill is None else fill[GUARD:-GUARD]   # rerun uses the table itself
            data[GUARD:-GUARD] = middle
            machine.mu.mem_write(BASE - GUARD, bytes(data))

            machine.call(ADDR, limit=60_000_000)
            eip_after = machine.mu.reg_read(emu.UC_X86_REG_EIP)
            got = machine.read(BASE - GUARD, GUARD + SPAN + GUARD)
        finally:
            machine.mu.mem_write(BASE - GUARD, saved_region)   # restore even on failure

        if eip_after != emu.RET_MAGIC:       # a real return, not a budget stop
            raise SystemExit(f"did not return (EIP {eip_after:#x})")
        got_table = got[GUARD:-GUARD]
        got_low = bytes(data[:GUARD])
        want_high = bytes(data[-GUARD:])
        if got[:GUARD] != got_low:
            idx = next(k for k in range(GUARD) if got[k] != got_low[k])
            raise SystemExit(f"low guard changed at -{GUARD - idx:#x}: got={got[idx]:#02x} want={got_low[idx]:#02x}")
        if got[-GUARD:] != want_high:
            idx = next(k for k in range(GUARD) if got[GUARD + SPAN + k] != want_high[k])
            raise SystemExit(f"high guard changed at +{SPAN + idx:#x}: "
                             f"got={got[GUARD + SPAN + idx]:#02x} want={want_high[idx]:#02x}")
        return got_table

    for number, (name, fill) in enumerate(cases):
        got_table = run_case(fill)
        if got_table != want_table:
            idx = next(k for k in range(SPAN) if got_table[k] != want_table[k])
            raise SystemExit(
                f"case {number} {name}: table differs at +{idx:#x} (row {idx // 32}, "
                f"byte {idx % 32}): got={got_table[idx]:#02x} want={want_table[idx]:#02x}")
    print(f"ok: {len(cases)} cases of FUN_004f7cc0 (light_ramp_build), "
          f"{SPAN} table bytes compared each time")

    if args.mutation_check:
        for mutation in MUTATIONS:
            want = model_table(mutation)
            first_bad = None
            for number, (name, fill) in enumerate(cases):
                got_table = run_case(fill)          # real code; only the expectation is planted
                if got_table != want:
                    idx = next(k for k in range(SPAN) if got_table[k] != want[k])
                    first_bad = (number, name, idx, got_table[idx], want[idx])
                    break
            if first_bad is None:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            number, name, idx, got_v, want_v = first_bad
            print(f"caught {mutation}: case {number} {name} differs at +{idx:#x} "
                  f"(row {idx // 32}, byte {idx % 32}): got={got_v:#02x} want={want_v:#02x}")


if __name__ == "__main__":
    main()