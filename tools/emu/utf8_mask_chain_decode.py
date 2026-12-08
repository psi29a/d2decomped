# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_006c75b0 (utf8_mask_chain_decode) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python utf8_mask_chain_decode.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 006c75b0

FUN_006c75b0 decodes one code point from a byte string through a chain of lead-byte mask
tests (measured 2026-12-05; XrefsTo found no static caller). It zeroes the counter at
*param_2 when that pointer is valid, returns -1 for a null buffer or a leading NUL, counts
only the non-NUL bytes it reads into *param_2 (a leading NUL leaves the count at 0, and a
NUL inside a sequence returns -1 without being counted, so C2 00 gives -1 with a count of
1), and classifies the lead byte: 0xC0..0xDF need one continuation (payload b & 0x1f),
0xE0..0xEF two (b & 0xf), 0xF0..0xF7 three (b & 7), 0xF8..0xFB four (b & 3), 0xFC..0xFD
five (b & 1); bytes below 0x80 return the byte itself and 0x80..0xBF / 0xFE / 0xFF give
0x80000000. Overlong forms decode (C0 80 yields code point 0). Each continuation byte is
counted before its (b & 0xc0) == 0x80 check, and the accumulator shifts left by six per
step. The oracle enumerates every lead byte and walks corrupted and random sequences
against a model built from the disassembly alone.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
ADDR = 0x6C75B0

MASK32 = 0xFFFFFFFF
PAD = 96                                    # zero padding so the walk never reads past the buffer


class CaseFailure(Exception):
    pass


def classify(lead):
    """(need, payload) for a lead byte; (None, None) marks ASCII or an invalid lead."""
    if (lead & 0xFE) == 0xFC:
        return 5, lead & 1
    if (lead & 0xFC) == 0xF8:
        return 4, lead & 3
    if (lead & 0xF8) == 0xF0:
        return 3, lead & 7
    if (lead & 0xF0) == 0xE0:
        return 2, lead & 0xF
    if (lead & 0xE0) != 0xC0:
        return None, None                  # b < 0x80 returns the byte; else 0x80000000
    return 1, lead & 0x1F


def decode(data, bug=None):
    """(ret, count) the walk produces over ``data``; ``bug`` bends one decision for mutants."""
    count = 0                               # *param_2 is zeroed on entry by the real function

    def bump():
        nonlocal count
        count += 1

    b = data[0] if data else 0              # an empty buffer's first padded byte is the NUL the real walk reads
    if b == 0:                              # an empty or NUL-leading string is -1, count stays 0
        return -1, count
    bump()                                  # the lead byte counts whatever class it lands in
    need, acc = classify(b)
    if need is None:
        if b < 0x80:
            return b, count                 # ASCII: the byte value itself
        return (b if bug == "ascii_returns_byte" else 0x80000000), count
    if bug == "reject_overlong_2byte" and need == 1 and acc == 0:
        return 0x80000000, count            # bent: C0/C1-style overlong leads refused
    pos = 1
    for _ in range(need):
        c = data[pos]; pos += 1
        if c == 0:                          # a NUL mid-sequence is -1 and the byte is NOT counted
            return -1, count
        bump()                              # continuations count before the validity check
        if (c & 0xC0) != 0x80:
            if bug == "count_after_validity":
                count -= 1                  # bent: only valid bytes count
            return 0x80000000, count
        shift = 5 if bug == "shift_by_5" else 6
        acc = ((acc << shift) | (c & 0x3F)) & MASK32
    return acc, count


def pad(data):
    return bytes(data) + b"\x00" * PAD


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--count", type=int, default=50)
    parser.add_argument("--seed", type=int, default=20261205)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count <= 0:
        raise SystemExit("--count must be greater than 0")
    exe = args.exe
    env_var = os.environ.get("D2_GAME_EXE")
    if exe is None:
        exe = Path(env_var) if env_var else Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != GAME_SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")

    machine = emu.Emu(str(exe))
    counter_ptr = machine.alloc(8)

    def run(data, out_ptr=counter_ptr):
        """One call; returns the real (ret, *out). Seeds the counter with a canary value."""
        buf = machine.alloc(len(data) + PAD)
        machine.mu.mem_write(buf, pad(data))
        if out_ptr:
            machine.w32(out_ptr, 0xDEADBEEF)
        got = machine.call(ADDR, buf & MASK32, (out_ptr or 0) & MASK32) & MASK32
        if machine.mu.reg_read(emu.UC_X86_REG_EIP) != emu.RET_MAGIC:
            raise CaseFailure(f"{data[:16].hex()}: call did not return")
        return got, (machine.r32(out_ptr) if out_ptr else 0)

    def expect(data):
        """Check the real walk against the model on ``data``."""
        want_ret, want_count = decode(data)
        real = run(data)
        if real[0] != (want_ret & MASK32) or real[1] != (want_count & MASK32):
            raise CaseFailure(f"{data.hex()[:48]}: real {real}, want ({want_ret:#x}, {want_count})")

    expect(b"")                                                    # NUL start -> -1, 0 counted
    expect(b"A\x00")                                               # ASCII lead returns the byte (65)
    expect(b"\x01\x00")                                            # lowest ASCII value
    expect(b"\x7f\x00")                                            # highest ASCII value
    expect(b"\xc2\xa2\x00")                                        # C2 A2 = U+00A2
    expect(b"\xc0\x80\x00")                                        # overlong NUL decodes to 0
    expect(b"\xe1\x80\x80\x00")                                    # three-byte lead
    expect(b"\xf0\x9f\x82\x80\x00")                                # four-byte U+1F680
    expect(b"\xfc\x80\x80\x80\x80\x80\x00")                        # five-byte lead, payload 1 -> 1<<30
    expect(b"\xf7\x80\x80\x80\x80\x80\x00")                        # payload 7 << 30 wraps mod 2**32
    expect(b"\xc2A\x00")                                           # malformed continuation counts too
    expect(b"\xc2\x00")                                            # NUL mid-sequence is not counted
    expect(b"\xe1\x80\x00")                                        # NUL after one good continuation
    expect(b"\x80")                                                # stray continuation as lead
    expect(b"\xfe")                                                # invalid lead 0xFE
    expect(b"\xff\x00")                                            # invalid lead 0xFF

    machine.w32(counter_ptr, 0xDEADBEEF)                           # null param_1, live counter
    got = machine.call(ADDR, 0, counter_ptr & MASK32) & MASK32
    count = machine.r32(counter_ptr)
    if got != MASK32 or count != 0:
        raise CaseFailure(f"null buffer: real ret={got:#x}, counter={count:#x}; want -1, 0")

    for lead in range(1, 256):                                     # every first byte, both sides of each class edge
        need, _payload = classify(lead)
        seq = bytes([lead]) + (bytes([0xB8] * need) if need else b"") + b"\x00"
        expect(seq)

    rng = random.Random(args.seed)                                 # random well-formed and corrupted walks
    for _ in range(args.count):
        lead = rng.choice([0x41, rng.randrange(0x80, 0xC0), rng.randrange(0xC0, 0xFE)])
        need, _payload = classify(lead)
        if need is None:
            seq = bytes([lead])                                    # ASCII (returns itself) or an invalid lead
        else:
            seq = bytearray(bytes([lead]) + bytes(rng.randrange(0x80, 0xC0) for _ in range(need)))
            if len(seq) > 1 and rng.randrange(4) == 0:             # corrupt one continuation slot
                at = rng.randrange(1, len(seq))
                seq[at] = rng.choice([0x41, 0x00, 0xC1])
            else:
                seq += b"\x00"
        expect(bytes(seq))

    for seq in (b"A\x00", b"\xc2\xa2\x00", b"\xe1\x80\x80\x00"):   # the same walks with a null counter
        got, _ = run(seq, out_ptr=0)
        want_ret, _want_count = decode(seq)
        if got != (want_ret & MASK32):
            raise CaseFailure(f"null counter {seq.hex()}: real ret={got:#x}, want {want_ret:#x}")

    print("all scenarios ok")

    if args.mutation_check:
        cases = [                                                 # each mutant must diverge on a tested input
            ("ascii_returns_byte", b"\xfe\x00"),                   # an invalid lead would return the byte itself
            ("count_after_validity", b"\xc2\x41\x00"),             # the malformed continuation would not count
            ("shift_by_5", b"\xc2\xa2\x00"),                       # accumulator would shift by five, not six
            ("reject_overlong_2byte", b"\xc0\x80\x00"),            # an overlong two-byte lead would be refused
        ]
        for name, seq in cases:
            real = run(seq)
            bent_ret, bent_count = decode(seq, bug=name)
            if real[0] == (bent_ret & MASK32) and real[1] == (bent_count & MASK32):
                raise CaseFailure(f"mutant {name} was not caught")
            print(f"mutant {name}: caught — seq {seq.hex()}: real {real}, bent ({bent_ret:#x}, {bent_count})")
        print("mutants ok")


if __name__ == "__main__":
    main()