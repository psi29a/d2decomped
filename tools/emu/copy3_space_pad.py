# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_005031d0 (copy3_space_pad) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python copy3_space_pad.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 005031d0

FUN_005031d0 writes one four-byte label, EAX the destination and EDX the
source string. It copies source bytes into the label in order while they are
non-zero, up to three of them; the first zero byte (or running out at three)
ends the copy and every remaining slot gets 0x20. A plain `ret`, no return
value, and only its first three source bytes are ever read: a longer string is
truncated, and nothing past the destination's four bytes or into the source is
written. Only caller: composite_layer_names (FUN_00503740) at 0x50383c, which
uses it for the layer name slots; measured 2026-12-04.

The oracle guards both watched regions, seeds the destination with a pattern so
a missing write is visible, and compares the full four label bytes plus every
guard byte against the expectation built from the source string alone. Single
bytes are swept across all 256 values (the first-slot decision), then random
strings of length 0..7 exercise the second and third slots with and without
embedded zeros. Each call must reach the return: EIP is checked against
RET_MAGIC rather than relying on the budget expiring.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
ADDR = 0x5031D0
LABEL = 4              # the destination is exactly four bytes
GUARD = 32             # guard region on each side of both watched buffers

LIMIT = 10_000


def model(src, mutation=None):
    """The four label bytes FUN_005031d0 must produce for one source string.

    Only the first three readable source bytes matter; `src` may be shorter
    (the oracle's source buffer is zero-padded) or longer than three.
    """
    pad = 0x20 if mutation != "pad_zero" else 0x00                 # bug: pads with NUL
    out = bytearray(LABEL)
    n = 0
    while n < LABEL - 1:                                            # bug in copy_at_most_2 shrinks this to 2
        stop = 2 if mutation == "copy_at_most_2" else LABEL - 1
        if n >= stop:
            break
        b = src[n] & 0xFF if n < len(src) else 0                    # the oracle's source buffer is zero-padded
        if mutation != "always_read_three":                         # bug: no zero test, reads all three
            if b == 0:
                break
        out[n] = b
        n += 1
    for i in range(n, LABEL):
        out[i] = pad
    return bytes(out)


def fixed_cases():
    """Single bytes across the whole domain, then strings that exercise every
    stop position of the first three slots."""
    cases = [bytes([v]) for v in range(256)]                        # '' vs '\x00' decided by byte 0
    return cases + [b"", b"A", b"AB", b"ABC", b"ABCDE",            # truncated long string
                    b"A\x00C", b"\x00A\x00B", b"A\x00\x00C",
                    b"\xff\x20\x41\x7e\x80", b"  ", b" \x00"]


def random_cases(rng, n):
    """Random source strings of length 0..7 with zeros anywhere."""
    cases = []
    for _ in range(n):
        size = rng.randint(0, 7)
        body = bytes(rng.getrandbits(8) for _ in range(size))
        # longer junk tail so a bug that reads past byte 2 would change the result
        tail = bytes((0x5A - i) & 0xFF for i in range(6))
        cases.append(body + tail if size else tail)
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

    def run_case(src):
        whole = (bytes((i * 17 + 3) & 0xFF for i in range(GUARD))
                 + bytes((i * 29 + 41) & 0xFF for i in range(LABEL))
                 + b"\x5A" * GUARD)                                 # patterned destination, guards on both sides
        label_mem = machine.alloc(len(whole))                       # one contiguous block, written once
        machine.mu.mem_write(label_mem, whole)
        src_mem = machine.alloc(max(len(src), 1))                   # read-only source; a bug that wrote here shows up below
        machine.mu.mem_write(src_mem, src)
        got_ret = machine.call(ADDR, regs={"eax": label_mem + GUARD, "edx": src_mem}, limit=LIMIT)
        eip_after = machine.mu.reg_read(emu.UC_X86_REG_EIP)
        if eip_after != emu.RET_MAGIC:      # the plain ret unwound to a real return
            raise SystemExit(f"src={src!r}: did not return (EIP {eip_after:#x}, got eax {got_ret:#x})")
        region = machine.read(label_mem, LABEL + GUARD * 2)
        src_back = machine.read(src_mem, max(len(src), 1))
        return region, whole, src_back

    def tag(mutation):
        return "" if mutation is None else f"mutation {mutation}"

    def check(mutation):
        for number, src in enumerate(cases):
            got_region, seed_region, src_back = run_case(src)
            if src_back[:len(src)] != src:  # the source is read-only: a bug that wrote it shows here
                raise SystemExit(
                    f"{tag(mutation)} case {number} src={src!r}: source buffer was modified "
                    f"(got 0x{src_back[:8].hex()}, want 0x{src[:8].hex()})")
            want_label = model(src, mutation)
            want_region = seed_region[:GUARD] + want_label + b"\x5A" * GUARD
            if got_region != want_region:
                idx = next(k for k in range(len(want_region)) if got_region[k] != want_region[k])
                where = f"guard-low byte {-GUARD - idx:#x}" if idx < GUARD else (
                    f"label byte {idx - GUARD}" if idx < GUARD + LABEL else f"guard-high byte +{LABEL + idx - GUARD:#x}")
                raise SystemExit(
                    f"{tag(mutation)} case {number} src={src!r}: memory differs at {where}: "
                    f"got 0x{got_region[idx]:02x} want 0x{want_region[idx]:02x}")

    rng = random.Random(args.seed)
    cases = fixed + random_cases(rng, args.count - len(fixed))
    check(None)
    print(f"ok: {len(cases)} cases of FUN_005031d0 (copy3_space_pad)")
    if args.mutation_check:
        for mutation in ("pad_zero", "always_read_three", "copy_at_most_2"):
            try:
                check(mutation)
            except SystemExit as err:
                print(f"caught {mutation}: {err}")
            else:
                raise SystemExit(f"FAIL mutation {mutation} not caught")


if __name__ == "__main__":
    main()