#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_00446840: Copy chat name to dst, stripping '*account' suffix unless leading '*'.

    cd tools/emu && .venv/bin/python chat_strip_account_suffix.py \
        --exe /path/to/game.exe --mutation-check

# gaps-runs: 00446840
"""

import argparse
import hashlib
import random
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x00446840
STR_FIND_CHAR = 0x00413490
MEMCPY = 0x006829C0
STR_COPY = 0x004135D0
CALL_LIMIT = 20000

CLAIMS = (
    "skip_leading_star_guard",
    "wrong_search_char",
    "skip_nul_terminator",
    "copy_star_inclusive",
    "wrong_str_copy_limit",
    "skip_not_found_copy",
)


def model(src_bytes, defect=None):
    events = []
    if src_bytes.startswith(b"*") and defect != "skip_leading_star_guard":
        lim = 0x7FFFFFFE if defect == "wrong_str_copy_limit" else 0x7FFFFFFF
        events.append(("strcpy", lim))
        return (None, tuple(events))
    search_ch = 0x2B if defect == "wrong_search_char" else 0x2A
    events.append(("find_char", search_ch))
    pos = src_bytes.find(b"*")
    if pos == -1:
        if defect != "skip_not_found_copy":
            lim = 0x7FFFFFFE if defect == "wrong_str_copy_limit" else 0x7FFFFFFF
            events.append(("strcpy", lim))
        return (None, tuple(events))
    copy_len = (pos + 1) if defect == "copy_star_inclusive" else pos
    events.append(("memcpy", copy_len))
    nul_byte = 0xAA if defect == "skip_nul_terminator" else 0
    return (nul_byte, tuple(events))


def fixed_cases():
    return [
        (b"*account",),
        (b"hero*account",),
        (b"hero",),
        (b"a*b*c",),
        (b"",),
        (b"name*",),
    ]


def gen_cases(count, seed):
    rng = random.Random(seed)
    cases = list(fixed_cases())
    chars = b"abcde*"
    for _ in range(count):
        n = rng.randrange(0, 16)
        raw = bytes(rng.choice(chars) for _ in range(n))
        cases.append((raw,))
    return cases


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", required=True)
    ap.add_argument("--count", type=int, default=40)
    ap.add_argument("--seed", type=int, default=0x446840)
    ap.add_argument("--mutation-check", action="store_true")
    args = ap.parse_args()

    sha = hashlib.sha256(Path(args.exe).read_bytes()).hexdigest()
    assert sha == GAME_SHA256, f"unexpected game.exe sha256: {sha}"

    machine = emu.Emu(args.exe)
    src = machine.alloc(0x80)
    dst = machine.alloc(0x80)
    state = {"events": [], "src_bytes": b""}

    def on_find(e):
        assert e.arg(0) == src
        ch = e.arg(1) & 0xFF
        state["events"].append(("find_char", ch))
        idx = state["src_bytes"].find(bytes([ch]))
        return 0 if idx == -1 else (src + idx)

    def on_memcpy(e):
        assert e.arg(0) == dst
        assert e.arg(1) == src
        n = e.arg(2)
        state["events"].append(("memcpy", n))
        machine.mu.mem_write(dst, state["src_bytes"][:n])
        return dst

    def on_strcpy(e):
        assert e.arg(0) == dst
        assert e.arg(1) == src
        state["events"].append(("strcpy", e.arg(2)))
        return 0

    machine.hook(STR_FIND_CHAR, on_find, 2)
    machine.hook(MEMCPY, on_memcpy, 0)
    machine.hook(STR_COPY, on_strcpy, 3)

    cases = gen_cases(args.count, args.seed)
    actuals = []
    for (src_bytes,) in cases:
        machine.mu.mem_write(src, src_bytes + b"\x00")
        machine.mu.mem_write(dst, b"\xAA" * 0x40)
        state["events"].clear()
        state["src_bytes"] = src_bytes
        machine.call(FUNC, ecx=src, edx=dst, limit=CALL_LIMIT)
        pos = src_bytes.find(b"*")
        if (not src_bytes.startswith(b"*")) and pos != -1:
            nul_byte = machine.mu.mem_read(dst + pos, 1)[0]
        else:
            nul_byte = None
        actuals.append((nul_byte, tuple(state["events"])))

    for idx, (c, act) in enumerate(zip(cases, actuals, strict=True)):
        exp = model(*c)
        assert act == exp, f"case {idx} mismatch: actual={act} expected={exp}"

    if args.mutation_check:
        for defect in CLAIMS:
            caught = any(
                act != model(*c, defect=defect)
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
