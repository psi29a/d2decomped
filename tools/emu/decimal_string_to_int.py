# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_006c9a76 (decimal_string_to_int) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python decimal_string_to_int.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 006c9a76

FUN_006c9a76 converts a NUL-terminated digit string to its value (measured 2026-12-05;
XrefsTo found no static caller). Register arguments: ECX the string, EDX a pointer that
receives where parsing stopped, plus one stack argument — a pointer that receives the
value. The first character must pass a guard read from a byte table at DAT_0074c5c8
indexed by the sign-extended character (bit 1 marks the digits '0'..'9', and a few high
bytes pass too through negative indices). Each accepted character contributes
acc = acc * 10 + sext8(c) - 0x30 with 32-bit wrap; parsing stops at a NUL or at a
character that fails the guard, both of which end successfully with the stop offset. A
leading character that fails returns 0 and leaves the value slot untouched. The oracle
covers single digits, multi-digit values including overflow, mid-string stops, high-byte
characters, and random strings against a model built from the disassembly alone.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
ADDR = 0x6C9A76
GUARD_TABLE = 0x74C5C8                          # the byte table DAT_0074c5c8 (bit 1 per signed char)

MASK32 = 0xFFFFFFFF


class CaseFailure(Exception):
    pass


def sext8(c):
    """Sign-extend a byte the way MOVSX does."""
    return c - 256 if c >= 128 else c


def read_guard(machine):
    """One table entry per signed char, in index order -128..127."""
    return [machine.read(GUARD_TABLE + cv, 1)[0] for cv in range(-128, 128)]


def ok(c, guard):
    return guard[sext8(c) + 128] & 2 != 0


def parse(data, guard, mult=10, base=0x30, mid_fail_is_zero=False):
    """(ret, acc_or_None, stop_offset); None marks the failure path's untouched value slot.

    ``stop_offset`` is the index of the byte parsing stopped at: the NUL or the first
    character outside the table digits, and 0 when a leading character fails.
    """
    def at(i):
        return data[i] if i < len(data) else 0  # past the input the padding reads as NUL

    if not ok(at(0), guard):                    # a leading character outside the guard fails
        return 0, None, 0                       # *value untouched, end stays at the original pointer
    acc = 0
    i = 0                                       # index of the character currently in AL
    while True:
        acc = (acc * mult + sext8(at(i)) - base) & MASK32   # IMUL then LEA into ESI
        i += 1                                  # INC ECX
        c = at(i)                               # MOV AL,[ECX] — the next character
        if c == 0:                              # a NUL ends the walk successfully, at the NUL
            break
        if not ok(c, guard):                    # a mid-string failure ends successfully too
            return (0 if mid_fail_is_zero else 1), acc, i
    return 1, acc, i


def check(machine, data, guard, want=None):
    """Run the real function over ``data``; compare ret / written value / stop offset."""
    buf = bytes(data) + b"\x00" * 32            # zero padding keeps reads inside the allocation
    ptr = machine.alloc(len(buf) + 8)
    machine.mu.mem_write(ptr, buf)
    val_ptr = machine.alloc(8)
    machine.w32(val_ptr, 0xDEADBEEF)            # canary: a failure path must not touch it
    end_ptr = machine.alloc(8)
    machine.w32(end_ptr, 0)
    got = machine.call(ADDR, val_ptr & MASK32, ecx=ptr & MASK32, edx=end_ptr & MASK32) & MASK32
    if machine.mu.reg_read(emu.UC_X86_REG_EIP) != emu.RET_MAGIC:
        raise CaseFailure(f"data {data[:16].hex()}: call did not return")
    written = machine.r32(val_ptr)
    stop_off = (machine.r32(end_ptr) - (ptr & MASK32)) & MASK32   # full pointer, not its low byte

    if want is None:
        want = parse(data, guard)
    want_ret, want_acc, want_stop = want
    problems = []
    if got != (want_ret & MASK32):
        problems.append(f"ret {got} != want {want_ret}")
    if stop_off != want_stop:
        problems.append(f"stop offset {stop_off} != want {want_stop}")
    if want_acc is None:
        if written != 0xDEADBEEF:
            problems.append(f"failure path wrote value slot ({written:#x})")
    elif written != (want_acc & MASK32):
        problems.append(f"value {written:#x} != want {want_acc:#x}")
    if problems:
        raise CaseFailure(f"data {data[:24].hex()}: " + "; ".join(problems))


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
    guard = read_guard(machine)

    fixed = [b"", b"\x30", b"\x39\x00", b"5", b"12345", b"99999999",   # digits and the wrap corner
             b"12x34", b" x12", b"\xf8", b"\xff", b"\xf8\xf9"]          # mid-string stop, leading fail, high bytes
    for data in fixed:
        check(machine, data, guard)

    rng = random.Random(args.seed)                                     # random strings: digits dominate, others sprinkle in
    for _ in range(args.count):
        length = rng.randrange(0, 24)
        alphabet = [rng.randrange(48, 58) if rng.randrange(4) else rng.randrange(1, 256) for _ in range(length)]
        check(machine, bytes(alphabet) + b"\x00", guard)

    print("all scenarios ok")

    if args.mutation_check:
        cases = [
            ("digit offset one lower", lambda d, g: parse(d, g, base=0x2F), b"5"),
            ("acc*8 instead of acc*10", lambda d, g: parse(d, g, mult=8), b"12"),
            ("mid-string fail returns 0", lambda d, g: parse(d, g, mid_fail_is_zero=True), b"12x"),
        ]
        for name, bent_parse, data in cases:
            try:
                check(machine, data, guard, want=bent_parse(data, guard))
            except CaseFailure as err:
                print(f"mutant {name}: caught on data {data.hex()} — {err}")
            else:
                raise CaseFailure(f"mutant {name} was not caught on data {data}")
        print("mutants ok")


if __name__ == "__main__":
    main()