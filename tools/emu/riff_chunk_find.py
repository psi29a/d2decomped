#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_005166d0: RIFF/WAVE chunk scanner finding a FourCC tag in a byte buffer.

    cd tools/emu && .venv/bin/python riff_chunk_find.py \
        --exe /path/to/game.exe --mutation-check

# gaps-runs: 005166d0
"""

import argparse
import hashlib
import random
import struct
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x005166D0
CALL_LIMIT = 50000

CLAIMS = (
    "allow_short_header",
    "return_header_ptr",
    "skip_write_size_out",
    "skip_update_rem",
    "wrong_truncation_check",
    "single_chunk_only",
)


def model(base_ptr, buf_bytes, init_rem, target_tag, init_size_out, defect=None):
    rem = init_rem & 0xFFFFFFFF
    min_hdr = 7 if defect == "allow_short_header" else 8
    if rem < min_hdr:
        return (0, rem, init_size_out)
    pos = 0
    while True:
        rem = (rem - 8) & 0xFFFFFFFF
        chunk_tag, chunk_sz = struct.unpack_from("<II", buf_bytes, pos)
        pos += 8
        if chunk_tag == target_tag:
            ret_ptr = (base_ptr + pos - 8) if defect == "return_header_ptr" else (base_ptr + pos)
            out_sz = init_size_out if defect == "skip_write_size_out" else chunk_sz
            out_rem = init_rem if defect == "skip_update_rem" else rem
            return (ret_ptr & 0xFFFFFFFF, out_rem, out_sz)
        if defect == "single_chunk_only":
            return (0, rem, init_size_out)
        trunc = (rem <= chunk_sz) if defect == "wrong_truncation_check" else (rem < chunk_sz)
        if trunc:
            out_rem = init_rem if defect == "skip_update_rem" else rem
            return (0, out_rem, init_size_out)
        rem = (rem - chunk_sz) & 0xFFFFFFFF
        pos += chunk_sz
        if rem < 8:
            out_rem = init_rem if defect == "skip_update_rem" else rem
            return (0, out_rem, init_size_out)


def make_chunk(tag, payload):
    return struct.pack("<II", tag, len(payload)) + payload


def fixed_cases():
    fmt_tag = 0x20746D66
    data_tag = 0x61746164
    junk_tag = 0x4B4E554A
    c_fmt = make_chunk(fmt_tag, b"\x01" * 16)
    c_junk = make_chunk(junk_tag, b"\xAA" * 4)
    c_data = make_chunk(data_tag, b"\xBB" * 8)
    # 1. rem == 7 (short header)
    b1 = c_fmt
    # 2. first chunk matches
    b2 = c_fmt + c_data
    # 3. second chunk matches (skip junk)
    b3 = c_junk + c_fmt
    # 4. exact fit skip then end (rem == chunk_sz on non-match)
    b4 = c_junk
    # 5. truncated non-matching chunk (rem < chunk_sz)
    b5 = struct.pack("<II", junk_tag, 100) + b"\x00" * 10
    return [
        (b1, 7, fmt_tag, 0xDEAD),
        (b2, len(b2), fmt_tag, 0xDEAD),
        (b3, len(b3), fmt_tag, 0xDEAD),
        (b4, len(b4), data_tag, 0xDEAD),
        (b5, len(b5), data_tag, 0xDEAD),
    ]


def gen_cases(count, seed):
    rng = random.Random(seed)
    cases = list(fixed_cases())
    tags = [0x20746D66, 0x61746164, 0x4B4E554A, 0x5453494C, 0x74636166]
    for _ in range(count):
        n = rng.randint(1, 4)
        chunks = b""
        for _ in range(n):
            t = rng.choice(tags)
            p = bytes(rng.getrandbits(8) for _ in range(rng.randint(0, 20)))
            chunks += make_chunk(t, p)
        target = rng.choice(tags)
        rem = rng.choice([0, 7, len(chunks), max(0, len(chunks) - rng.randint(1, 12))])
        cases.append((chunks.ljust(128, b"\x00"), rem, target, rng.getrandbits(32)))
    return cases


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", required=True)
    ap.add_argument("--count", type=int, default=40)
    ap.add_argument("--seed", type=int, default=0x5166D0)
    ap.add_argument("--mutation-check", action="store_true")
    args = ap.parse_args()

    sha = hashlib.sha256(Path(args.exe).read_bytes()).hexdigest()
    assert sha == GAME_SHA256, f"unexpected game.exe sha256: {sha}"

    machine = emu.Emu(args.exe)
    data_buf = machine.alloc(0x200)
    rem_buf = machine.alloc(0x10)
    sz_buf = machine.alloc(0x10)

    cases = gen_cases(args.count, args.seed)
    actuals = []
    for buf_bytes, init_rem, target_tag, init_sz in cases:
        padded = buf_bytes.ljust(0x200, b"\x00")
        machine.mu.mem_write(data_buf, padded)
        machine.w32(rem_buf, init_rem)
        machine.w32(sz_buf, init_sz)
        eax = machine.call(
            FUNC,
            sz_buf,
            ecx=rem_buf,
            regs={"eax": data_buf, "ebx": target_tag},
            limit=CALL_LIMIT,
        )
        actuals.append((eax & 0xFFFFFFFF, machine.r32(rem_buf), machine.r32(sz_buf)))

    for idx, (c, act) in enumerate(zip(cases, actuals, strict=True)):
        exp = model(data_buf, *c)
        assert act == exp, f"case {idx} mismatch: actual={act} expected={exp}"

    if args.mutation_check:
        for defect in CLAIMS:
            caught = any(
                act != model(data_buf, *c, defect=defect)
                for c, act in zip(cases, actuals, strict=True)
            )
            assert caught, f"mutation not caught: {defect}"

    print(
        f"OK: {len(cases)} cases, {len(CLAIMS)} mutations"
        if args.mutation_check
        else f"OK: {len(cases)} cases"
    )


if __name__ == "__main__":
    main()
