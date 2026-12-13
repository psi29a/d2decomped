# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_0041fb40 (slog_indent_pad) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python slog_indent_pad.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 0041fb40

FUN_0041fb40 (0x41fb40..0x41fb76, 55 bytes) takes EDI an SLog log record —
the layout tools/emu/slog_stamp.py builds: length +0xc, indent +0x14, stamp
flag +0x18, text from +0x1c. It reads the indent with signed compares, skips a
non-positive one without writing anything, caps a positive one at 0x80, fills
the record's current end with that many spaces through FUN_00681ef0 (called
pointer, character, count; the caller cleans the words), writes the NUL after
them and grows +0xc by the count. Its only caller is slog_stamp (FUN_0041fba0),
which calls it after appending a timestamp or its spaces; slog_set_indent
(FUN_004200e0) writes +0x14, so this pads each line out to the record's indent.

The fill routine is hooked here and performs the write itself, so this checks
the function's own arithmetic: which count reaches the fill, where the NUL
lands and what +0xc becomes afterwards. The text window after the call is
compared byte for byte with a model written from the disassembly.
"""
import argparse
import hashlib
import os
import random
import struct
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_EIP

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
ADDR = 0x41fb40                        # slog_indent_pad: EDI the log record
FILL = 0x681ef0                        # the fill routine: pointer, character, count (caller cleans)
TEXT = 0x1C                            # the text buffer's offset in the record
AREA = 0x140                           # bytes of text watched after the call
CAP = 0x80                             # the indent's cap


class CaseFailure(Exception):
    pass


class World:
    """One machine; the fill hook writes into the record's own memory."""

    def __init__(self, machine):
        self.machine = machine
        machine.hook(FILL, self._fill, 0)

    def _fill(self, e):
        dst, ch, n = e.arg(0), e.arg(1), e.arg(2)
        if n > 0x10000:
            raise CaseFailure(f"fill count {n:#x} out of range")
        e.mu.mem_write(dst, bytes([ch & 0xFF]) * n)
        return dst


def setup(machine, length, indent):
    """A record with `length` bytes of text and the given indent; returns its address."""
    record = machine.alloc(TEXT + AREA + 0x10)
    machine.mu.mem_write(record, struct.pack("<7i", 0, 0, 0, length, 0, indent, 0)
                        + b"\xEE" * AREA)
    machine.mu.mem_write(record + TEXT, bytes((0x41 + (i % 26)) for i in range(length)))
    return record


def real_flow(length, indent):
    """The (window bytes, +0xc value) the stock entry produces for one case."""
    buf = bytearray(b"\xEE" * AREA)
    buf[:length] = bytes((0x41 + (i % 26)) for i in range(length))
    if indent > 0:                       # signed test at 0x41fb46
        count = min(indent, CAP)         # the cap at 0x41fb4e..0x41fb50
        buf[length:length + count] = b" " * count
        buf[length + count] = 0
        length += count
    return bytes(buf), length & 0xFFFFFFFF


def mutated_flow(length, indent, mutation):
    """The same for a bent model; `mutation` must diverge on some fixed case."""
    buf = bytearray(b"\xEE" * AREA)
    buf[:length] = bytes((0x41 + (i % 26)) for i in range(length))
    if mutation == "indent_as_unsigned":      # the signed test becomes an unsigned one
        value = indent & 0xFFFFFFFF           # -1 turns into a huge positive
        positive = value != 0
    else:
        value, positive = indent, indent > 0
    if not positive:
        return bytes(buf), length & 0xFFFFFFFF  # nothing written, the length stands
    count = value if mutation == "indent_uncapped" else min(value, CAP)
    fill = b"\x00" if mutation == "fill_char_zero" else b" "
    buf[length:length + count] = fill * count
    if mutation != "no_terminator":
        buf[length + count] = 0
    new_len = length if mutation == "length_not_advanced" else length + count
    return bytes(buf), new_len & 0xFFFFFFFF


def check_case(world, machine, length, indent, mutation=None):
    record = setup(machine, length, indent)
    want = mutated_flow(length, indent, mutation) if mutation else real_flow(length, indent)
    machine.call(ADDR, regs={"edi": record}, limit=200)
    got_window = bytes(machine.read(record + TEXT, AREA))
    got_length = machine.r32(record + 0xC) & 0xFFFFFFFF
    if machine.mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
        raise CaseFailure("instruction cap")
    diffs = []
    if got_window != want[0]:
        at = next((i for i in range(min(len(got_window), len(want[0])))
                   if got_window[i] != want[0][i]), AREA)
        diffs.append(f"window: first difference at text +{at:#x} "
                     f"(got {got_window[at]:#04x}, model wants {want[0][at]:#04x})")
    if got_length != want[1]:
        diffs.append(f"+0xc: got {got_length:#x}, model says {want[1]:#x}")
    if diffs:
        raise CaseFailure(f"{mutation or 'model'}: " + "; ".join(diffs))


# Fixed scenarios; each bend below must diverge from at least one of them.
FIXED_CASES = [
    (3, 5),      # a basic pad after three bytes of text
    (0, 0x81),   # one over the cap: the count clamps to 0x80
    (2, -1),     # a negative indent writes nothing
    (4, 0),      # a zero indent writes nothing either
]

# Model defects; each must diverge from the real code on at least one fixed case.
MUTATIONS = [
    ("indent_uncapped", "the cap is skipped and the raw indent pads"),
    ("indent_as_unsigned", "a negative indent passes the positive test and pads"),
    ("length_not_advanced", "+0xc stays where it was after the pad"),
    ("fill_char_zero", "the pad is written with NULs instead of spaces"),
    ("no_terminator", "the NUL after the pad is not written"),
]


def random_case(rng):
    length = rng.randrange(0, 48)
    indent = rng.choice((-3, -1, 0, 1, 2, 5, 63, 127, 128, 129, 200, rng.randrange(-8, 300)))
    return length, indent


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--count", type=int, default=60)
    parser.add_argument("--seed", type=int, default=20261213)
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
    world = World(machine)
    rng = random.Random(args.seed)
    cases = list(FIXED_CASES)
    while len(cases) < args.count:
        cases.append(random_case(rng))

    for case_index, (length, indent) in enumerate(cases):
        try:
            check_case(world, machine, length, indent)
        except CaseFailure as e:
            raise SystemExit(f"case {case_index}: FAIL: {e}") from None
    print(f"{len(cases)} cases ok")

    if not args.mutation_check:
        return

    uncaught = []
    for name, _ in MUTATIONS:
        caught_at = None
        for case_index, (length, indent) in enumerate(FIXED_CASES):
            try:
                check_case(world, machine, length, indent, mutation=name)
            except CaseFailure:
                caught_at = case_index
                break
        if caught_at is None:
            print(f"mutant {name}: NOT CAUGHT")
            uncaught.append(name)
        else:
            print(f"mutant {name}: caught by fixed case {caught_at}")

    if uncaught:
        raise SystemExit(f"mutants not caught: {', '.join(uncaught)}")


if __name__ == "__main__":
    main()