# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_0051dd50 (checksum_encode) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python checksum_encode.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 0051dd50

FUN_0051dd50 is a cdecl-style helper taking an output dword in EDI and a byte
buffer in EDX, with plain `ret`. It zeroes the output dword, then runs eight
passes over sixteen consecutive bytes of the buffer starting at EDX+1-1 = the
first byte. Each pass reads two bytes, looks both up in the signed table at
0x6df238 (sign-extended), combines them as t2 + 3*t1*8 wrapping mod 2^32, and
when that value reaches 0x100 unsigned it subtracts 0x100 and ORs the pass bit
(1 << pass, since the bit counter doubles each pass) into the output dword. The
adjusted value's high and low nibbles are then emitted as hex digits (adding
0x37 past 9, else 0x30) in place over the two source bytes, which advance by two
each pass. EAX ends holding the last written low digit; EBX/ESI were only loop
carriers.

The sole caller is FUN_0051ddd0 at 0x51de2b (XrefsTo one entry, measured
2026-12-05): it fills a local buffer through FUN_004135d0 first and passes EDI
and EDX pointing into its own frame. The function writes only the sixteen buffer
bytes and the one output dword, so the oracle compares whole guarded arenas
against an independent model that replicates the eight-pass arithmetic from the
buffer contents and the table bytes read once from the image; EAX's final digit
is checked too. Fixed cases use all-zeros, all-0xff, a searched pattern whose
mask bit lands on one pass only, a searched pattern the unsigned-table mutant
cannot reproduce, and garbage preset at the output dword (which the entry
zeroing must erase); `--mutation-check` plants one defect at a time in
the model and every mutant must be caught by a fixed case.
"""
import argparse
import hashlib
import os
import random
import struct
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_EAX, UC_X86_REG_EIP, UC_X86_REG_ESP

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
ADDR = 0x51DD50
M32 = 0xFFFFFFFF

TABLE = 0x6DF238            # the 256-byte signed lookup the function reads
ARENA = 64
GUARD = 32
COMPARE = ARENA + 2 * GUARD       # guard ring, working area, guard ring
OUT_OFF = GUARD                   # output dword inside the compared window
BUF_OFF = OUT_OFF + 16            # sixteen bytes after it, room between
PATTERN = b"\x9e" * COMPARE


class CaseFailure(Exception):
    pass


def s8(v):
    return v - 256 if v > 127 else v


def load_table(machine):
    """Returns (sign-extended list, raw bytes) of the 256-byte lookup."""
    raw = machine.read(TABLE, 256)
    return [s8(b) for b in raw], raw


def simulate(data, table, raw, mutation=None):
    """Returns (new buffer bytes, mask dword, final EAX digit byte)."""
    data = bytearray(data)
    if mutation == "source_shifted_by_one":
        # The shifted reads can touch one byte past the fixture; pad so the
        # mutant stays indexable (it only has to diverge from the real run).
        data.extend(b"\x00")
    passes = 7 if mutation == "passes_count_7" else 8
    shift = 1 if mutation == "source_shifted_by_one" else 0
    mask = 0
    eax = 0
    for i in range(passes):
        p = i * 2 + shift
        if mutation == "table_unsigned":
            t1, t2 = raw[data[p]], raw[data[p + 1]]   # bug: no sign extension
        else:
            t1, t2 = table[data[p]], table[data[p + 1]]
        c = (t1 * 3) & M32
        v = (t2 + c * 8) & M32
        wrapped = v >= 0x100
        bit = 1 << i
        if mutation == "wrap_bit_never_set":
            wrapped = False
        elif mutation == "wrap_bit_set_always":
            wrapped = True
        elif mutation == "bit_value_fixed":
            bit = 1
        if wrapped:
            v = (v - 0x100) & M32
            mask |= bit
        hi = (v >> 4) & 0xF
        lo = v & 0xF
        digit_hi = hi + (0x37 if hi > 9 else 0x30)
        digit_lo = lo + (0x37 if lo > 9 else 0x30)
        if mutation == "digit_bias_inverted":
            digit_hi = hi + (0x30 if hi > 9 else 0x37)
            digit_lo = lo + (0x30 if lo > 9 else 0x37)
        if mutation == "hex_digits_swapped":
            data[p], data[p + 1] = digit_lo, digit_hi
        else:
            data[p], data[p + 1] = digit_hi, digit_lo
        eax = digit_lo
    return bytes(data[:16]), mask, eax


def build_arena(machine, data):
    # One allocation holds a leading slack, the compared window (guard, working
    # area, guard) and trailing slack, so every read stays inside mapped memory.
    region = machine.alloc(ARENA + 4 * GUARD)
    start = region + GUARD
    img = bytearray(PATTERN)
    img[BUF_OFF:BUF_OFF + 16] = data
    # Output dword starts as garbage; the entry zeroing must erase it.
    img[OUT_OFF:OUT_OFF + 4] = b"\xde\xad\xbe\xef"
    machine.mu.mem_write(start, bytes(img))
    return start


def run_case(machine, table, raw, data, mutation=None):
    base = build_arena(machine, data)
    want_bytes, want_mask, want_eax = simulate(data, table, raw, mutation)

    machine.call(ADDR, ecx=0, edx=base + BUF_OFF,
                 regs={"EDI": base + OUT_OFF}, limit=10_000)

    if machine.mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
        raise CaseFailure("the function did not return")
    esp = machine.mu.reg_read(UC_X86_REG_ESP)
    want_esp = emu.STACK + emu.STACK_SIZE - 0x1000
    if esp != want_esp:
        raise CaseFailure(f"stack dirty after return: {esp:#x}, want {want_esp:#x}")

    got = bytes(machine.read(base, COMPARE))
    want = bytearray(PATTERN)
    want[BUF_OFF:BUF_OFF + 16] = want_bytes
    want[OUT_OFF:OUT_OFF + 4] = struct.pack("<I", want_mask)
    if got != bytes(want):
        diffs = [i for i in range(len(got)) if got[i] != want[i]]
        raise CaseFailure(f"arena differs at {diffs[:8]} of {len(diffs)} bytes")
    got_eax = machine.mu.reg_read(UC_X86_REG_EAX) & 0xFF
    if got_eax != (want_eax & 0xFF):
        raise CaseFailure(f"final EAX byte = {got_eax:#x}, want {want_eax & 0xFF:#x}")


def find_patterns(table, raw, rng):
    """Fixtures aimed at each mutant class.

    Returns (zeros, ff, partial, diverging): `partial` has a mask strictly
    between 0 and 0xff so the always-set wrap-bit mutant differs; `diverging`
    makes the unsigned-table lookup produce different output bytes or a
    different wrap mask than the signed one. That last fixture is a hard
    requirement: the run stops when no pattern turns up.
    """
    def popcount(mask):
        return bin(mask).count("1")

    zero = bytes(16)
    ff = bytes([0xFF] * 16)
    partial = None
    diverging = None
    for _ in range(20000):
        pat = bytes(rng.randrange(256) for _ in range(16))
        if partial is None and 0 < popcount(simulate(pat, table, raw)[1]) < 8:
            partial = pat
        plain = simulate(pat, table, raw)
        unsigned = simulate(pat, table, raw, "table_unsigned")
        if diverging is None and (unsigned[0] != plain[0] or unsigned[1] != plain[1]):
            diverging = pat
        if partial is not None and diverging is not None:
            break
    if diverging is None:
        raise SystemExit("find_patterns: no fixture diverges under table_unsigned")
    return zero, ff, partial or bytes(16), diverging


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=7)
    parser.add_argument("--count", type=int, default=200)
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
    table, raw = load_table(machine)
    rng = random.Random(args.seed)
    zero, ff, partial, diverging = find_patterns(table, raw, rng)
    fixed = [zero, ff, partial, diverging]
    n_random = max(0, args.count - len(fixed))
    randoms = [bytes(rng.randrange(256) for _ in range(16)) for _ in range(n_random)]

    failures = 0
    for index, data in enumerate(fixed + randoms):
        try:
            run_case(machine, table, raw, data)
        except (CaseFailure, RuntimeError) as e:
            failures += 1
            print(f"case {index} {data.hex()}: FAIL: {e}")
    if failures:
        raise SystemExit(f"{failures} of {len(fixed + randoms)} cases failed")
    print(f"{len(fixed + randoms)} cases ok")

    if args.mutation_check:
        uncaught = []
        for mutation in [
            "table_unsigned",
            "wrap_bit_never_set",
            "wrap_bit_set_always",
            "bit_value_fixed",
            "digit_bias_inverted",
            "hex_digits_swapped",
            "passes_count_7",
            "source_shifted_by_one",
        ]:
            caught_at = None
            for index, data in enumerate(fixed + randoms):
                try:
                    run_case(machine, table, raw, data, mutation=mutation)
                except (CaseFailure, RuntimeError):
                    caught_at = index
                    break
            if caught_at is None:
                uncaught.append(mutation)
                print(f"mutant {mutation}: NOT CAUGHT")
            elif caught_at >= len(fixed):
                uncaught.append(mutation)
                print(f"mutant {mutation}: only caught at case {caught_at}, not by a fixed case")
            else:
                print(f"mutant {mutation}: caught by case {caught_at}")
        if uncaught:
            raise SystemExit(f"uncaught mutants: {uncaught}")
        print("8 mutants caught")


if __name__ == "__main__":
    main()