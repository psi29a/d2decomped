# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_00524360 (copy_and_expand_words) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python copy_and_expand_words.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 00524360

FUN_00524360 takes a source pointer in ECX and a destination pointer in EDX,
plain `ret`, no stack argument. It first copies eight 16-bit words (sixteen
bytes) from the source to dst[+0 .. +14]. Then it runs exactly forty-four
iterations over a state u cycling 0..7: each pass writes the word
(base[(u+2) mod 8] >> 7 | base[(u+1) mod 8] << 9), read from the current base,
into base + (u + 8) words, and advances the base by sixteen bytes only after a
pass whose old u was 7. The writes therefore creep forward across the buffer,
reaching about dst + 103 bytes, over values the same loop wrote earlier. EAX is
a leftover equal to 44 mod 8 = 4 on every input because the pass count is fixed.

Callers are both in FUN_00524780 at 0x5247bf and 0x5247d8 (XrefsTo two entries,
measured 2026-12-05): the first passes four dwords copied off a record struct
into a local source buffer with the destination inside a per-index table entry
at 0x882878 + index * 0x68; the second uses a zeroed stack buffer. The caller
has no name of its own in names.tsv and is cited by address.

The oracle fills source and destination windows with distinct patterns inside
one guarded allocation sized past the last touched byte, runs the real code
against an independent model that mirrors the decompiled loop, and compares the
whole window plus EAX. `--mutation-check` plants one defect in the model per
run; every mutant must be caught by a fixed case. Fixed fixtures use words with
high bits set so both shift halves are visible, plus random sweeps.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_EIP, UC_X86_REG_ESP

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
ADDR = 0x524360

GUARD = 32
DST_N = 112                 # window compared; the loop reaches about +103 bytes
ITERATIONS = 44


class CaseFailure(Exception):
    pass


def model(src_words, dst_window, mutation=None):
    """Return the expected destination window. src_words is a list of eight
    16-bit values; dst_window is what was there before the call."""
    out = bytearray(dst_window)

    def rd(base_byte, word_index):
        pos = base_byte + 2 * word_index
        return int.from_bytes(out[pos:pos + 2], "little")

    source = list(src_words)
    if mutation == "copy_reversed":
        source = source[::-1]
    for j in range(8):
        out[2 * j:2 * j + 2] = (source[j] & 0xFFFF).to_bytes(2, "little")

    iterations = ITERATIONS
    if mutation == "loop_count_43":
        iterations -= 1
    elif mutation == "loop_count_45":
        iterations += 1

    u = 0
    base_byte = 0
    write_shift = 1 if mutation == "write_index_off_by_one" else 0
    for _ in range(iterations):
        next_u = (u + 1) & 7
        hi_word_idx, lo_word_idx = ((u + 1) % 8, (u + 2) % 8) if mutation == "roles_swapped" \
            else ((u + 2) % 8, (u + 1) % 8)
        hi = rd(base_byte, hi_word_idx) >> (7 if mutation != "high_shift_eight" else 8)
        lo = rd(base_byte, lo_word_idx) << (9 if mutation != "low_shift_ten" else 10)
        combined = (hi | lo) & 0xFFFF
        pos = base_byte + 2 * (u + 8 + write_shift)
        out[pos:pos + 2] = combined.to_bytes(2, "little")
        if u == 7:
            base_byte += 16                     # MOV param_2 += (u+1)&8 in C terms
        u = next_u

    return bytes(out)


def build_src(kind):
    if kind == 0:
        return [0x8001, 0xC280, 0x3456, 0xFEDC, 0x7FFF, 0x00FE, 0xABCD, 0x1357]
    if kind == 1:
        return [(0x80FF << (i % 2)) & 0xFFFF for i in range(8)]
    rng = random.Random(kind)
    return [rng.randrange(0, 0xFFFF) for _ in range(8)]


def execute(machine, src_base, dst_base, kind, pattern):
    """Fill the windows, call the real function, restore, and return (got_window, eax)."""
    src_words = build_src(kind)
    saved_dst = machine.read(dst_base, DST_N)
    saved_src_head = machine.read(src_base, 16)
    machine.mu.mem_write(dst_base, pattern)
    machine.mu.mem_write(src_base, b"".join(w.to_bytes(2, "little") for w in src_words))

    try:
        eax = machine.call(ADDR, ecx=src_base, edx=dst_base, limit=20_000)

        if machine.mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
            raise CaseFailure("the function did not return")
        esp = machine.mu.reg_read(UC_X86_REG_ESP)
        want_esp = emu.STACK + emu.STACK_SIZE - 0x1000
        if esp != want_esp:
            raise CaseFailure(f"stack dirty after return: {esp:#x}, want {want_esp:#x}")

        got = machine.read(dst_base, DST_N)
    finally:
        machine.mu.mem_write(dst_base, saved_dst)
        machine.mu.mem_write(src_base, saved_src_head)
    return got, eax


def run_case(machine, src_base, dst_base, kind):
    pattern = bytes((0x29 + i % 5) for i in range(DST_N))
    got, eax = execute(machine, src_base, dst_base, kind, pattern)

    want = model(build_src(kind), pattern)
    if got != want:
        diffs = [i for i in range(len(want)) if got[i] != want[i]]
        raise CaseFailure(f"destination differs at {diffs[:8]} of {len(diffs)} bytes")
    if eax != ITERATIONS % 8:
        raise CaseFailure(f"EAX = {eax:#x}, want {ITERATIONS % 8:#x}")


MUTATIONS = [
    "copy_reversed",
    "high_shift_eight",
    "low_shift_ten",
    "roles_swapped",
    "write_index_off_by_one",
    "loop_count_43",
    "loop_count_45",
]


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=7)
    parser.add_argument("--count", type=int, default=50)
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
    span = GUARD + 16 + 2 * GUARD + DST_N + GUARD
    base = machine.alloc(span)
    src_base = base + GUARD
    dst_base = src_base + 16 + 2 * GUARD

    rng = random.Random(args.seed)
    kinds = [0, 1] + [rng.randrange(2, 10_000_000) for _ in range(args.count - 2)]
    pattern = bytes((0x29 + i % 5) for i in range(DST_N))

    failures = 0
    for case_index, kind in enumerate(kinds):
        try:
            run_case(machine, src_base, dst_base, kind)
        except (CaseFailure, RuntimeError) as e:
            failures += 1
            print(f"case {case_index} (kind={kind}): FAIL: {e}")
            break
    if failures:
        raise SystemExit(f"{failures} case(s) failed")
    print(f"{len(kinds)} cases ok")

    if args.mutation_check:
        uncaught = []
        for mutation in MUTATIONS:
            caught_at = None
            for case_index, kind in enumerate(kinds):
                try:
                    got, _ = execute(machine, src_base, dst_base, kind, pattern)
                except RuntimeError:
                    continue
                if got != model(build_src(kind), pattern, mutation=mutation):
                    caught_at = case_index
                    break
            if caught_at is None:
                print(f"mutant {mutation}: NOT CAUGHT")
                uncaught.append(mutation)
            else:
                print(f"mutant {mutation}: caught by case {caught_at}")
        if uncaught:
            raise SystemExit(f"uncaught mutants: {uncaught}")
        print(f"{len(MUTATIONS)} mutants caught")


if __name__ == "__main__":
    main()