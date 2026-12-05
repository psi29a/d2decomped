# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_006c76c0 (utf8_mask_chain_encode) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python utf8_mask_chain_encode.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 006c76c0

FUN_006c76c0 encodes one code point into a NUL-terminated byte string (measured
2026-12-05; XrefsTo found no static caller). With a null output pointer it does nothing.
Otherwise it picks a width by unsigned threshold on the value: below 0x80 the single
value byte; below 0x800 a two-byte form ((v>>6)|0xC0 plus one continuation); below
0x10000 three bytes ((v>>12)|0xE0 plus two); below 0x200000 four ((v>>18)|0xF0 plus
three); below 0x400000 five ((v>>24)|0xF8 plus four); below 0x80000000 six
((v>>30)|0xFC plus five). Continuation bytes are (bits >> k) & 0x3f | 0x80, high bit set.
Values at or above 0x80000000 write a single NUL byte. The oracle canary-fills the
output buffer and compares every byte written, both sides of each threshold, plus random
32-bit values.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
ADDR = 0x6C76C0

MASK32 = 0xFFFFFFFF
FILL = 0xA5                                # canary byte so untouched padding is visible
BUF = 32                                   # every encoding fits (max 7 bytes written)


class CaseFailure(Exception):
    pass


def encode(value, bug=None):
    """The exact bytes FUN_006c76c0 writes for ``value``; ``bug`` bends one rule for mutants."""
    if value >= 0x80000000:
        out = [0]                           # only a NUL lands at out[0]
    elif value < 0x80:
        out = [value & 0xFF, 0]
    elif value < 0x800:
        out = [((value >> 6) | 0xC0), (((value & 0x3F) | 0x80)), 0]
    elif value < 0x10000:
        out = [((value >> 12) | 0xE0),
               (((value >> 6) & 0x3F) | 0x80), ((value & 0x3F) | 0x80), 0]
    elif value < 0x200000:
        out = [((value >> 18) | 0xF0),
               (((value >> 12) & 0x3F) | 0x80), (((value >> 6) & 0x3F) | 0x80), ((value & 0x3F) | 0x80), 0]
    elif value < 0x400000:
        out = [((value >> 24) | 0xF8),
               (((value >> 18) & 0x3F) | 0x80), (((value >> 12) & 0x3F) | 0x80),
               (((value >> 6) & 0x3F) | 0x80), ((value & 0x3F) | 0x80), 0]
    else:
        out = [((value >> 30) | 0xFC),
               (((value >> 24) & 0x3F) | 0x80), (((value >> 18) & 0x3F) | 0x80),
               (((value >> 12) & 0x3F) | 0x80), (((value >> 6) & 0x3F) | 0x80),
               ((value & 0x3F) | 0x80), 0]
    if bug == "no_nul_terminator":
        out.pop()                           # bent: the closing NUL is skipped
    elif bug == "cont_missing_high_bit" and len(out) > 2:
        out = [out[0]] + [(b & 0x7F) for b in out[1:-1]] + [out[-1]]   # continuations lose their high bit
    elif bug == "ascii_threshold_0xc0" and 0x80 <= value < 0xC0:
        out = [value & 0xFF, 0]             # bent: these values stay single-byte instead of two-byte form
    return out


def expected_buffer(want):
    """The full buffer the real function should leave behind."""
    return bytes(want) + bytes([FILL]) * (BUF - len(want))


def check(machine, value, want):
    """Run one encode into a canary buffer and compare every byte of it."""
    out_ptr = machine.alloc(BUF)
    machine.mu.mem_write(out_ptr, bytes([FILL]) * BUF)
    machine.call(ADDR, value & MASK32, out_ptr & MASK32)
    if machine.mu.reg_read(emu.UC_X86_REG_EIP) != emu.RET_MAGIC:
        raise CaseFailure(f"value {value:#x}: call did not return")
    actual = bytes(machine.read(out_ptr, BUF))
    if actual != expected_buffer(want):
        raise CaseFailure(f"value {value:#x}: wrote {actual.hex()} != want {expected_buffer(want).hex()}")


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

    fixed = [0x0, 0x1, 0x7F, 0x80, 0x81, 0x7FF, 0x800, 0xFFF, 0x10000,
             0x1FFFF, 0x200000, 0x3FFFFF, 0x400000, 0x7FFFFFFF,
             0x80000000, 0xC0000000, 0xFFFFFFFF]    # both sides of every threshold plus the corners
    for value in fixed:
        check(machine, value, encode(value))

    rng = random.Random(args.seed)                 # random values over the whole dword range
    for _ in range(args.count):
        if rng.randrange(4) == 0:
            value = rng.randrange(1 << 32)         # can land above 0x80000000 too
        else:
            value = rng.randrange(0, 0x400000)     # bias toward the multi-byte classes
        check(machine, value, encode(value))

    machine.call(ADDR, 0x12345678 & MASK32, 0)      # a null output pointer writes nothing
    if machine.mu.reg_read(emu.UC_X86_REG_EIP) != emu.RET_MAGIC:
        raise CaseFailure("null output pointer: call did not return")

    print("all scenarios ok")

    if args.mutation_check:
        cases = [                                  # each mutant must diverge on its input's full buffer
            ("no_nul_terminator", 0x1234),         # two-byte class; the closing NUL would be missing
            ("cont_missing_high_bit", 0x80),       # two-byte form; the continuation would lose its high bit
            ("ascii_threshold_0xc0", 0xA0),        # bent single-byte encoding where C2 A0 belongs
        ]
        for name, value in cases:
            out_ptr = machine.alloc(BUF)
            machine.mu.mem_write(out_ptr, bytes([FILL]) * BUF)
            machine.call(ADDR, value & MASK32, out_ptr & MASK32)
            real = bytes(machine.read(out_ptr, BUF))
            bent = expected_buffer(encode(value, bug=name))
            if real == bent:
                raise CaseFailure(f"mutant {name} was not caught on value {value:#x}")
            print(f"mutant {name}: caught — value {value:#x}: real {real.hex()}, bent {bent.hex()}")
        print("mutants ok")


if __name__ == "__main__":
    main()