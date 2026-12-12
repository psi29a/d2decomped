# SPDX-License-Identifier: GPL-3.0-or-later
"""Src/SubTile.cpp's zero-run scan against game.exe 1.14d: FUN_0060d310.

    cd tools/emu && .venv/bin/python subtile_run_count.py --exe /path/to/game.exe [--mutation-check]

FUN_0060d310 (138 bytes, 0x60d310..0x60d39a): `ECX` the byte to match, `EDX`
the scan start, `[EBP+8]` the end (exclusive), `[EBP+0xc]` the cap on the
count, `[EBP+0x10]` and `[EBP+0x14]` two `int*` out-flags, `RET 0x10`.
Fatal (`FUN_00408a60`, line `0x45`) when the end isn't past the start. Both
real callers (`FUN_0060d430` GRID, `FUN_0060d840`'s bigger compression
pipeline) pass `ECX` 0 and a cap of `0x7f`; see docs/research/re/subtile.md
"RUN".

No allocator or grid is needed: the function reads a plain buffer directly,
so it's run for real on one with nothing else of game.exe's hooked, except
`FUN_00408a60` (the fatal-error report), caught via `emu.Emu.fatal` rather
than let through to `ExitProcess`.
"""
import argparse
import hashlib
import os
import sys
from pathlib import Path

import emu

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x60D310
mutation = None

# (label, byte to match, buffer, start offset, cap)
CASES = (
    ("short_run_then_other_byte", 0, bytes([0, 0, 0, 1, 0, 0]), 0, 0x7F),
    ("run_exactly_to_end", 5, bytes([9, 5, 5, 5, 5]), 1, 0x7F),
    ("capped_then_more_to_end", 0, bytes([0]) * 10, 0, 4),
    ("capped_then_more_then_other", 0, bytes([0]) * 10 + bytes([9]), 0, 4),
    ("cap_equals_remaining", 7, bytes([7, 7, 7]), 0, 3),
    ("single_byte_match", 2, bytes([2]), 0, 0x7F),
    ("single_byte_mismatch", 2, bytes([9]), 0, 0x7F),
    ("start_at_last_byte_mismatch", 3, bytes([3, 3, 9]), 2, 0x7F),
    ("zero_cap_at_a_match", 0, bytes([0, 0, 0]), 0, 0),
    ("zero_byte_real_usage_shape", 0, bytes([0] * 0x7F + [1] * 0x10), 0, 0x7F),
)


def model(byte_val, buf, start, end, cap):
    """FUN_0060d310's own answer: (count, eof, atend)."""
    pos, count = start, 0
    while pos < end and buf[pos] == byte_val and (count < cap if mutation != "no_cap" else True):
        pos += 1
        count += 1
    if pos == end:
        return count, 0 if mutation == "eof_inverted" else 1, 0
    more = pos
    while more < end and (buf[more] == byte_val if mutation != "second_scan_ignores_byte" else True):
        more += 1
    atend = 1 if more == end else 0
    if mutation == "atend_inverted":
        atend = 1 - atend
    return count, 0, atend


def real_run(e, byte_val, buf, start, cap):
    buffer = e.put(buf)
    out_eof, out_atend = e.alloc(4), e.alloc(4)
    e.w32(out_eof, 0xDEADBEEF)
    e.w32(out_atend, 0xDEADBEEF)
    count = e.call(FUNC, buffer + len(buf), cap, out_eof, out_atend, ecx=byte_val, edx=buffer + start, limit=200000)
    return count, e.r32(out_eof), e.r32(out_atend)


MUTATIONS = ("no_cap", "eof_inverted", "atend_inverted", "second_scan_ignores_byte")


def check(exe):
    e = emu.Emu(exe)
    e.hook(0x408A60, emu.Emu.fatal, 0)
    for label, byte_val, buf, start, cap in CASES:
        end = len(buf)
        want = model(byte_val, buf, start, end, cap)
        got = real_run(e, byte_val, buf, start, cap)
        if got != want:
            raise AssertionError(f"{label}: game.exe {got}, model {want}")

    # The fatal gate: an empty or inverted range (end <= start) must not run the scan.
    try:
        real_run(e, 0, bytes([0, 0]), 2, 0x7F)   # start == end
    except SystemExit:
        pass
    else:
        raise AssertionError("start == end must hit the fatal-error report")
    return len(CASES) + 1


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--exe", type=Path, default=Path(os.environ.get("D2_MPQ_DIR", ".")) / "bin" / "game.exe")
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if hashlib.sha256(args.exe.read_bytes()).hexdigest() != SHA256:
        raise SystemExit("requires the repo's reference game.exe 1.14d")
    print(f"ok: {check(str(args.exe))} subtile run-scan cases (FUN_0060d310)")
    if args.mutation_check:
        global mutation
        for name in MUTATIONS:
            mutation = name
            try:
                check(str(args.exe))
            except AssertionError:
                print(f"caught: {name}")
            else:
                print(f"NOT CAUGHT: {name}")
                return 1
            finally:
                mutation = None
    return 0


if __name__ == "__main__":
    sys.exit(main())
