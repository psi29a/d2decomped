# SPDX-License-Identifier: GPL-3.0-or-later
r"""Verify FUN_00528480 (srp_m2_hash) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python srp_m2_hash.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 00528480

FUN_00528480(A, M1, K, out), four stack words and `ret 0x10`, writes the SRP
session proof M2 = SHA-1(A, M1, K) to `out` (srp-sha.md's table; its callers
are the 0x54 M2 check FUN_00528890 at 0x5288bb and the server-side record
filler FUN_00528c60 at 0x528c81, XrefsTo measured 2026-12-24). The three
segments keep their documented lengths - 32 bytes of A, 20 of M1 and 40 of K
- go to the SHA engine in that order through sha1_init_b (FUN_00529f50), two
update calls (FUN_00529f80) and sha1_final_b (FUN_0052a040), which writes the
twenty digest bytes; nothing else is read or written but those buffers, and
the stack cookie check runs for real. srp-sha.md measured the engine itself
against hashlib.sha1, so the model here is one-shot hashlib over the plain
concatenation: any wrong order, length, trim or short copy shows up in the
digest bytes at `out`.

The oracle plants four adjacent guarded buffers behind a sentinel world - A,
M1, K and the dirty destination - calls the function with real pointers and
compares the whole world byte for byte against the expected digest. Fixed
cases pin the concatenation with distinct patterns, an all-zero set (no leading
zero trim happens here, unlike FUN_0052a120) and a period-five pattern; every
mutation must be caught by a fixed case, so `--count 1` proves the same thing
as the default run. The function's EAX is undocumented and unclaimed.
"""
import argparse
import hashlib
import os
import random
from collections import namedtuple
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
ADDR = 0x528480
A_LEN = 0x20                 # the A update's PUSH 0x20 at 0x5284aa
M1_LEN = 0x14                # the M1 update's PUSH 0x14 at 0x5284b6
K_LEN = 0x28                 # the K update's PUSH 0x28 at 0x5284c2
OUT_LEN = 0x14               # a SHA-1 digest
GUARD = 0x20
OFF_A = GUARD
OFF_M1 = OFF_A + A_LEN       # adjacent: a length change reaches the next buffer
OFF_K = OFF_M1 + M1_LEN
OFF_OUT = OFF_K + K_LEN
WORLD_SIZE = OFF_OUT + OUT_LEN + GUARD

MUTATIONS = (
    "the_a_and_m1_segments_swap",       # SHA-1(M1, A, K)
    "the_k_segment_moves_before_m1",    # SHA-1(A, K, M1)
    "the_a_length_loses_its_last_byte", # the 32-byte update reads 31
    "the_m1_length_gains_the_next_byte", # the 20-byte update reads K's first byte too
    "the_k_length_loses_its_first_byte", # the 40-byte update skips one
    "leading_zero_bytes_are_trimmed",   # A's zeros dropped as in FUN_0052a120
    "only_the_k_segment_is_hashed",     # SHA-1(K) alone
    "the_digest_copy_is_four_bytes_short",  # four of the twenty never land
)

Case = namedtuple("Case", "a m1 k out_initial")


def expected_digest(case, mutation):
    """The bytes `out` must hold under a mutation."""
    a, m1, k = case.a, case.m1, case.k
    if mutation == "the_a_and_m1_segments_swap":
        data = m1 + a + k
    elif mutation == "the_k_segment_moves_before_m1":
        data = a + k + m1
    elif mutation == "the_a_length_loses_its_last_byte":
        data = a[:-1] + m1 + k
    elif mutation == "the_m1_length_gains_the_next_byte":
        data = a + m1 + k[:1] + k          # adjacent memory: K's first byte again
    elif mutation == "the_k_length_loses_its_first_byte":
        data = a + m1 + k[1:]
    elif mutation == "leading_zero_bytes_are_trimmed":
        data = a.lstrip(b"\0") + m1 + k
    elif mutation == "only_the_k_segment_is_hashed":
        data = k
    else:
        data = a + m1 + k
    return hashlib.sha1(data).digest()


def sentinel(seed, size):
    """Non-zero filler, so a write anywhere in the world shows up."""
    return bytes(((i * 31 + seed) % 251) or 0x5B for i in range(size))


def pattern(seed, size):
    """Distinct-value filler: every byte differs from its neighbour's."""
    return bytes((i * 37 + seed * 11) & 0xFF for i in range(size))


def fixed_cases():
    dirty = pattern(9, OUT_LEN)
    return [
        # three distinct patterns: any order, trim or length change moves the digest
        Case(pattern(1, A_LEN), pattern(2, M1_LEN), pattern(3, K_LEN), dirty),
        # A is all zeros but its last byte: a trimmed or shortened read loses it
        Case(b"\0" * (A_LEN - 1) + b"\xFF", pattern(4, M1_LEN), pattern(5, K_LEN), dirty),
        # the all-zero set: the plain concatenation of ninety-two zeros, no trim
        Case(b"\0" * A_LEN, b"\0" * M1_LEN, b"\0" * K_LEN, pattern(7, OUT_LEN)),
        # a period-five pattern in every buffer and a clean destination
        Case(bytes((i % 5) * 0x11 for i in range(A_LEN)),
             bytes((i % 5) * 0x23 for i in range(M1_LEN)),
             bytes((i % 5) * 0x37 for i in range(K_LEN)),
             b"\0" * OUT_LEN),
    ]


def random_case(rng):
    """Random bytes everywhere, with A sometimes starting on zero bytes so the
    trim mutation keeps meeting real shapes."""
    def blob(size):
        return rng.randbytes(size)

    a = blob(A_LEN)
    if rng.random() < 0.3:
        zeros = rng.randrange(1, 4)
        a = b"\0" * zeros + a[zeros:]
    out_initial = rng.choice((b"\0" * OUT_LEN, rng.randbytes(OUT_LEN)))
    return Case(a, blob(M1_LEN), blob(K_LEN), out_initial)


class Rig:
    def __init__(self, machine):
        self.machine = machine
        self.base = machine.alloc(WORLD_SIZE)

    def image(self, case):
        """The world before the call: sentinel everywhere except the four buffers,
        which carry the case's bytes and its dirty destination."""
        mem = bytearray(sentinel(13, WORLD_SIZE))

        def put(off, data):
            mem[off:off + len(data)] = data

        put(OFF_A, case.a)
        put(OFF_M1, case.m1)
        put(OFF_K, case.k)
        put(OFF_OUT, case.out_initial)
        return bytes(mem)

    def run(self, case):
        """One call against the real code. Returns (post-image, pre-image)."""
        machine = self.machine
        pre = self.image(case)
        machine.mu.mem_write(self.base, pre)
        try:
            machine.call(ADDR, self.base + OFF_A, self.base + OFF_M1, self.base + OFF_K,
                         self.base + OFF_OUT, limit=50_000)
        except RuntimeError as err:
            raise SystemExit(f"the call faulted: {err}") from None
        return machine.read(self.base, WORLD_SIZE), pre


def compare(number, case, post, pre, mutation):
    """The world against the expected digest landing in `out`. Raises on a difference."""
    want = bytearray(pre)
    digest = expected_digest(case, mutation)
    copied = digest[:16] if mutation == "the_digest_copy_is_four_bytes_short" else digest
    want[OFF_OUT:OFF_OUT + len(copied)] = copied
    if post != bytes(want):
        idx = next(k for k in range(len(post)) if post[k] != want[k])
        raise SystemExit(f"case {number}: world differs at offset {idx:#x}: "
                         f"got={post[idx]:#02x} want={want[idx]:#02x}")


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=20261224)
    parser.add_argument("--count", type=int, default=300)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count <= 0:
        raise SystemExit("--count must be greater than 0 (the fixed cases always run)")

    exe = args.exe
    if exe is None:
        env = os.environ.get("D2_GAME_EXE")
        exe = Path(env) if env else Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != GAME_SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")

    rig = Rig(emu.Emu(str(exe)))
    fixed = fixed_cases()
    rng = random.Random(args.seed)
    cases = list(fixed) + [random_case(rng) for _ in range(max(args.count - len(fixed), 0))]

    def check(number, case, mutation):
        post, pre = rig.run(case)
        compare(number, case, post, pre, mutation)

    try:
        for number, case in enumerate(cases):
            check(number, case, None)
    except SystemExit:
        raise
    print(f"ok: {len(cases)} cases for FUN_{ADDR:08x} (srp_m2_hash)")

    if args.mutation_check:
        caught = 0
        for mutation in MUTATIONS:
            bad = None
            for number, case in enumerate(cases):
                try:
                    check(number, case, mutation)
                except SystemExit as err:
                    bad = str(err)
                    break
            if bad is None:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            caught += 1
            print(f"caught FUN_{ADDR:08x}.{mutation}: {bad}")
        print(f"ok: {caught} mutations caught for FUN_{ADDR:08x}")


if __name__ == "__main__":
    main()