# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_006c7030 (utf16_to_utf8_len) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python utf16_to_utf8_len.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 006c7030

FUN_006c7030 walks a buffer of UTF-16 code units (2 bytes each) until it meets a NUL
unit, accumulating the width in bytes of that unit's code point encoded as UTF-8:
+1 for <= 0x7f, +2 / +3 / +4 buckets up to 0x200000, and it joins a high surrogate
(0xD800..0xDBFF) with a following low one (0xDC00..0xDFFF) into a single code point.
It stops at the length window given by the second argument (a run of `0x7fffffff` means
unbounded) and returns -1 in that case; otherwise it returns the accumulated byte total.
Either way, when a third argument is present it stores the number of code units scanned
(including the NUL). Measured 2026-12-05; XrefsTo found no static caller. The oracle
models the walk on the very bytes it hands to game.exe and checks every branch.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
ADDR = 0x6C7030

MASK32 = 0xFFFFFFFF
UNLIMITED = 0x7FFFFFFF


class CaseFailure(Exception):
    pass


def u16(buf, off):
    """Read a little-endian ushort at a byte offset; zero past the end (the padding we allocate)."""
    if off + 2 > len(buf):
        return 0
    return buf[off] | (buf[off + 1] << 8)


def model(buf, len_param, bug=None):
    """(ret, units_consumed) the walk produces; ``bug`` bends one decision for the mutants."""
    end_units = None if len_param == UNLIMITED else len_param

    def at_end(byte_pos):
        return end_units is not None and byte_pos // 2 >= end_units

    acc = 0
    pos = 0                                        # a byte offset into buf, as EDX tracks it
    while True:
        if at_end(pos):                            # the window ran out before a NUL -> -1 (or the count)
            return (-1 if bug != "exhaustion_returns_count" else acc), (pos if bug == "out_in_bytes_not_units" else pos // 2)
        hi = u16(buf, pos); pos += 2
        code = hi
        if (hi - 0xD800) & MASK32 <= 0x3FF and bug != "surrogate_pair_split":   # a high surrogate may join its low half
            if at_end(pos):
                return (-1 if bug != "exhaustion_returns_count" else acc), (pos if bug == "out_in_bytes_not_units" else pos // 2)
            lo = u16(buf, pos)                                           # peek only; the pointer passes it when combined
            if (lo - 0xDC00) & MASK32 <= 0x3FF:
                code = (((hi - 0xD7F7) << 10) & MASK32) + lo; code &= MASK32
                pos += 2                                                  # the low half is consumed with the pair
        if code < 0x80:
            acc += 1
            if code == 0:                           # a NUL unit ends the walk with a positive total
                return acc, (pos if bug == "out_in_bytes_not_units" else pos // 2)
            continue
        if code < 0x800:
            acc += 2
        elif code < 0x10000:
            acc += 3
        elif code < 0x200000:
            acc += 4
        elif code < 0x4000000:
            acc += 5
        elif code <= UNLIMITED:
            acc += 6
        else:
            acc += 2


def build_buf(units):
    """Pack each code unit as two little-endian bytes, with zero padding so window reads stay inside."""
    out = bytearray()
    for u in units:
        out.append(u & 0xFF)
        out.append((u >> 8) & 0xFF)
    return bytes(out) + b"\x00" * 128


def check_case(machine, units, len_param):
    buf = build_buf(units)
    ptr = machine.alloc(len(buf) + 32)
    machine.mu.mem_write(ptr, buf)
    out = machine.alloc(8)
    want_ret, want_units = model(buf, len_param)
    got_ret = machine.call(ADDR, ptr & MASK32, len_param & MASK32, out & MASK32) & MASK32
    got_units = machine.r32(out)
    if got_ret != (want_ret & MASK32) or got_units != (want_units & MASK32):
        raise CaseFailure(f"units {units} len {len_param}: real ret={got_ret} units={got_units}, "
                          f"model ret={want_ret} units={want_units}")


def mutated_check(machine, units, len_param, mutant):
    """One bent walk; a note when the real function disagrees with it (mutant caught)."""
    buf = build_buf(units)
    ptr = machine.alloc(len(buf) + 32)
    machine.mu.mem_write(ptr, buf)
    out = machine.alloc(8)
    got_ret = machine.call(ADDR, ptr & MASK32, len_param & MASK32, out & MASK32) & MASK32
    got_units = machine.r32(out)
    want_ret, want_units = model(buf, len_param, bug=mutant)
    if got_ret != (want_ret & MASK32) or got_units != (want_units & MASK32):
        return f"units {units} len {len_param}: real ret={got_ret} units={got_units}, bent ret={want_ret} units={want_units}"
    return None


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
    if exe is None:
        env_var = os.environ.get("D2_GAME_EXE")
        exe = Path(env_var) if env_var else Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != GAME_SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")

    machine = emu.Emu(str(exe))

    check_case(machine, [0x0000], 4)                          # a lone NUL: ret 1 (its byte), one unit
    check_case(machine, [0x0041, 0x0000], 4)                  # "A" + NUL
    check_case(machine, [0x0041, 0x0042, 0x0000], 6)          # "AB" + NUL: two ASCII units plus the terminator
    check_case(machine, [0x0100, 0x0000], 4)                  # U+0100 (two bytes) + NUL
    check_case(machine, [0x20AC, 0x0000], 4)                  # U+20AC (three bytes) + NUL
    check_case(machine, [0xD83D, 0xDE00, 0x0000], 6)          # U+1F600 as a surrogate pair (four bytes) + NUL
    check_case(machine, [0xD83D, 0x41, 0x0000], 4)            # high surrogate not followed by a low one: it stands alone
    check_case(machine, [0x0041, 0x0042], 2)                  # the window runs out before any NUL: ret -1
    check_case(machine, [0x0041], 0)                          # zero length: -1 with zero units stored

    rng = random.Random(args.seed)                            # random walks over a mix of ASCII / BMP / surrogate code units
    for _ in range(args.count):
        n = rng.randrange(1, 6)
        units = []
        for _ in range(n):
            kind = rng.randrange(3)
            if kind == 0:
                units.append(rng.randrange(1, 0x80))          # single byte
            elif kind == 1:
                units.append(rng.randrange(0x80, 0x800))      # two bytes
            else:
                hi = rng.randrange(0xD800, 0xDC00)            # a high surrogate (paired or lone)
                units.append(hi if rng.randrange(2) == 0 else rng.choice([rng.randrange(0xDC00, 0xE000), hi]))
        units.append(0x0000)                                  # terminate so most walks end positively
        len_param = UNLIMITED if rng.randrange(4) == 0 else rng.randrange(len(units), len(units) + 6)
        check_case(machine, units, len_param)
    print("all scenarios ok")

    if args.mutation_check:
        cases = [                                             # each mutant needs input its bend shows up in
            ("out_in_bytes_not_units", [0x0041, 0x0042, 0x0000], 6),   # stored count would be bytes (6), not units (3)
            ("surrogate_pair_split", [0xD83D, 0xDE00, 0x0000], 6),     # the pair would count as two lone code points
            ("exhaustion_returns_count", [0x0041, 0x0042], 2),         # running out of the window would give the count, not -1
        ]
        for name, units, len_param in cases:
            note = mutated_check(machine, units, len_param, name)
            if not note:
                raise CaseFailure(f"mutant {name} was not caught")
            print(f"mutant {name}: caught — {note}")
        print("mutants ok")


if __name__ == "__main__":
    main()