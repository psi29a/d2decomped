# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_00517a36 (bytes_match) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python bytes_match.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 00517a36

FUN_00517a36 takes two pointers in ECX and EDX plus a byte count at [ebp+8]
and returns with `ret 0x4`: EAX is 1 when the first n bytes at both pointers are
equal, 0 otherwise. It saves the pointers into [ebp-4]/[ebp-8], moves them to
EDI/ESI, then handles the head per the low two bits of n: zero skips ahead, one
compares a single byte, two compares two bytes and three compares three; each
mismatch jumps to the zero-return path and each match advances both pointers by
the number of bytes covered. The remainder goes through SHR ECX,2 then
CMPSD.REPE over (n >> 2) dwords with ES:EDI against DS:ESI; a differing dword
ends the loop early and ZF sends execution to the zero-return path too. The
function writes nothing anywhere: only registers and the stack move.

No code or data reference points at it (XrefsTo empty, measured 2026-12-05), so
the semantics stand on the disassembly alone. The oracle builds two arenas whose
content is position-dependent and identical across the buffers, plus a four-byte
decoy window right after each buffer with different bytes on each side: an over
read into the decoys flips the result, while mismatch cases placed in the last
compared dword catch an under read. Fixed cases cover n = 0 through the head
sizes (1, 2, 3), word boundaries and a large n; mismatches sit at byte 0, mid
word and the final position. `--mutation-check` plants one defect at a time in
the model; every mutant must be caught by a fixed case.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_EIP, UC_X86_REG_ESP

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
ADDR = 0x517A36

DECOY_A = b"\xaa\xaa\xaa\xaa"     # decoy after buffer A; differs from DECOY_B
DECOY_B = b"\xbb\xbb\xbb\xbb"


def structured(n):
    """Position-dependent content: any shifted comparison mismatches."""
    return bytes((i * 7 + 3) & 0xFF for i in range(n))


class CaseFailure(Exception):
    pass


def simulate(a, b, n, mutation=None):
    """Replicate FUN_00517a36's decision path; each mutant bends one step."""
    head = {0: 0, 1: 1, 2: 2, 3: 3}[n & 3]
    if mutation == "head_shift_one":
        head = max(head - 1, 0)             # bug: the head covers one byte less
    elif mutation == "head_off_by_two":
        head = max(head - 2, 0)

    for i in range(head):
        if a[i] != b[i]:
            return 0

    words = n >> 2
    if mutation == "word_count_short":
        words = max(words - 1, 0)           # bug: one dword fewer than needed
    elif mutation == "word_count_long":
        words += 1                          # bug: reads past the span into the decoys

    for w in range(words):
        off = head + 4 * w
        if a[off:off + 4] != b[off:off + 4]:
            return 0
    return 0 if mutation == "result_inverted" else 1


def build_arena(machine, n, mismatch_at=None):
    """Two arenas [content n][decoy 4]; optionally corrupt one byte of A."""
    size = n + 8
    a = machine.alloc(size)
    b = machine.alloc(size)
    content = structured(n)
    machine.mu.mem_write(a, content + DECOY_A)
    machine.mu.mem_write(b, content + DECOY_B)
    if mismatch_at is not None:
        corrupted = bytearray(content)
        corrupted[mismatch_at] ^= 0xFF
        machine.mu.mem_write(a, bytes(corrupted) + DECOY_A)
    return a, b


def run_case(machine, spec, mutation=None):
    n, mismatch_at = spec
    a, b = build_arena(machine, n, mismatch_at)
    img_a = bytes(machine.read(a, n + 8))
    img_b = bytes(machine.read(b, n + 8))

    # The model works on the same full images it wrote (content plus the decoy
    # window), derived from the inputs alone; there are no hooks because the
    # function writes nothing and reads only its own buffers.
    content = structured(n)
    eff_a = bytearray(content)
    if mismatch_at is not None:
        eff_a[mismatch_at] ^= 0xFF
    want = simulate(bytes(eff_a) + DECOY_A, content + DECOY_B, n, mutation)

    eax = machine.call(ADDR, n, ecx=a, edx=b, limit=10_000)

    if machine.mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
        raise CaseFailure("the function did not return")
    esp = machine.mu.reg_read(UC_X86_REG_ESP)
    want_esp = emu.STACK + emu.STACK_SIZE - 0x1000
    if esp != want_esp:
        raise CaseFailure(f"stack dirty after return: {esp:#x}, want {want_esp:#x}")
    if eax != want:
        raise CaseFailure(f"EAX = {eax}, want {want} (n={n}, mismatch_at={mismatch_at})")

    if bytes(machine.read(a, n + 8)) != img_a or bytes(machine.read(b, n + 8)) != img_b:
        raise CaseFailure("an arena was modified")


FIXED_SPECS = [
    # (n, mismatch position or None)
    (0, None),                      # no bytes compared at all
    (1, None), (2, None), (3, None),# each head size with identical content
    (4, None), (5, None), (7, None), (8, None), (9, None),   # word boundaries
    (64, None),                     # many CMPSD iterations
    (8, 0),                         # mismatch in the very first byte
    (8, 3),                         # mismatch at the last head-position byte
    (8, 5),                         # mismatch inside the first dword
    (12, 11),                       # mismatch in the final compared byte
    (5, 4), (6, 5), (7, 6),         # mismatches on the last byte of each head class
]


def random_spec(rng):
    n = rng.randrange(0, 96)
    if rng.random() < 0.4 and n:
        return (n, rng.randrange(n))
    return (n, None)


MUTATIONS = [
    "result_inverted",
    "head_shift_one",
    "head_off_by_two",
    "word_count_short",
    "word_count_long",
]


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=1)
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
    rng = random.Random(args.seed)
    n_random = max(0, args.count - len(FIXED_SPECS))
    specs = list(FIXED_SPECS) + [random_spec(rng) for _ in range(n_random)]

    failures = 0
    for index, spec in enumerate(specs):
        try:
            run_case(machine, spec)
        except (CaseFailure, RuntimeError) as e:
            failures += 1
            print(f"case {index} {spec}: FAIL: {e}")
    if failures:
        raise SystemExit(f"{failures} of {len(specs)} cases failed")
    print(f"{len(specs)} cases ok")

    if args.mutation_check:
        uncaught = []
        for mutation in MUTATIONS:
            caught_at = None
            for index, spec in enumerate(specs):
                try:
                    run_case(machine, spec, mutation=mutation)
                except (CaseFailure, RuntimeError):
                    caught_at = index
                    break
            if caught_at is None:
                uncaught.append(mutation)
                print(f"mutant {mutation}: NOT CAUGHT")
            elif caught_at >= len(FIXED_SPECS):
                uncaught.append(mutation)
                print(f"mutant {mutation}: only caught at case {caught_at}, not by a fixed case")
            else:
                print(f"mutant {mutation}: caught by case {caught_at} {specs[caught_at]}")
        if uncaught:
            raise SystemExit(f"uncaught mutants: {uncaught}")
        print(f"{len(MUTATIONS)} mutants caught")


if __name__ == "__main__":
    main()