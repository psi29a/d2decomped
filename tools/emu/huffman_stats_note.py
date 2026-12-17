# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify game.exe 1.14d's Huffman statistics note, FUN_0040b130.

Run: cd tools/emu; .venv/bin/python -u huffman_stats_note.py --exe ../../../deps/bin/game.exe --mutation-check

# gaps-runs: 0040b130

The statistics-only call of net-join.md's Compression section, run by the
packet framing in `FUN_0052b330` (the one XrefsTo site, 0x52b3b0). ECX the
buffer, EDX the length, plain `RET`.

Per byte it bumps the 64-bit histogram entry of that symbol (the table at
0x75b7a0, stride 8) and adds the symbol's Huffman code length (the byte at
0x7076c0) to a bit total. The encoded size is `(bits + 7) >> 3 + 1`, and
when that reaches 0xf0 one more byte joins it and the header word count
becomes 2 (the caller's 1- or 2-byte length header). Three 64-bit totals at
0x75bfa0 then take the raw length, the encoded size and the header count;
a zero length still adds the 1 encoded byte and the 1 header word.

The rig snapshots the histogram, the totals and the code-length table around
each run, so the per-symbol deltas and the three totals are part of what the
cases pin. Fixed cases cover a mixed buffer, a zero length, a big buffer
past the 0xf0 mark, one sitting just inside the window, a repeated high
byte, a single byte and an alternating pair; more are random.
`--mutation-check` plants defects in the model and requires each to be
caught.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import (UC_X86_REG_EBX, UC_X86_REG_EBP, UC_X86_REG_ECX,
                               UC_X86_REG_EDX, UC_X86_REG_EIP, UC_X86_REG_ESI,
                               UC_X86_REG_ESP, UC_X86_REG_EDI)

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x40B130
HIST = 0x75B7A0                                # the per-symbol 64-bit histogram
HIST_SIZE = 0x800
TABLE = 0x7076C0                               # the 256 Huffman code lengths
TABLE_SIZE = 0x100
TOTALS = 0x75BFA0                              # raw, encoded and header totals
TOTALS_SIZE = 0x18
GUARD_SIZE = 16
GUARD_FILL = 0x6B
KEEP_EBX = 0x12345678                           # a register the run must keep
KEEP_ESI = 0x9ABCDEF0                           # a register the run must restore
KEEP_EDI = 0x51525354                           # a register the run must restore
LIMIT = 100000
FINAL_ESP = emu.STACK + emu.STACK_SIZE - 0x1000


class CaseFailure(Exception):
    pass


class Case:
    """One note: a buffer and its length."""

    def __init__(self, machine, data):
        self.data = bytes(data)
        self.buf = machine.alloc(len(self.data) + GUARD_SIZE)
        self.arm(machine)

    def arm(self, machine):
        """Put the buffer back the way the note starts from."""
        machine.mu.mem_write(self.buf, self.data)
        machine.mu.mem_write(self.buf + len(self.data),
                             bytes((GUARD_FILL,)) * GUARD_SIZE)


def bits_of(table, data):
    return sum(table[b] for b in data)


def predict(case, table, claim=None):
    """The histogram deltas, the totals and the encoded size left in EAX."""
    data = case.data
    n = len(data)
    hist = [0] * 256
    counted = data[:-1] if claim == "bits_missing_last" else data
    for b in data:
        hist[0 if claim == "hist_symbol_zero" else b] += 1
    if claim == "hist_count_wrong":
        hist = [v + 1 if v else 0 for v in hist]
    bits = bits_of(table, counted)
    enc = (bits + 7) >> 3
    if claim == "encoded_shift_wrong":
        enc = bits >> 3
    enc += 1
    if claim == "encoded_plus_two":
        enc += 1
    threshold = 0x100 if claim == "big_threshold_wrong" else 0xF0
    big = enc >= threshold
    hdr = 2 if (big or claim == "header_always_two") else 1
    if claim == "header_always_one":
        hdr = 1
    if big and claim != "encoded_big_no_plus_one":
        enc += 1
    raw = n
    if claim == "raw_delta_wrong":
        raw += 1
    if claim == "raw_delta_zero":
        raw = 0
    if claim == "zero_len_totals" and n == 0:
        raw, enc, hdr = 0, 0, 0
    return hist, (raw, enc, hdr), enc


def run(machine, case):
    return machine.call(FUNC, ecx=case.buf, edx=len(case.data), limit=LIMIT,
                        regs={"ebx": KEEP_EBX, "esi": KEEP_ESI, "edi": KEEP_EDI})


def qwords(machine, addr, size):
    raw = machine.read(addr, size)
    return [int.from_bytes(raw[i:i + 8], "little") for i in range(0, size, 8)]


def deltas(before, after):
    return [(a - b) & 0xFFFFFFFFFFFFFFFF for a, b in zip(after, before)]


def verify(machine, case, table, claim=None):
    """One real note against the model, or against a bent model when claimed."""
    case.arm(machine)
    hist_before = qwords(machine, HIST, HIST_SIZE)
    totals_before = qwords(machine, TOTALS, TOTALS_SIZE)
    table_before = machine.read(TABLE, TABLE_SIZE)
    want_hist, want_totals, want_eax = predict(case, table, claim)
    got = run(machine, case)
    diffs = []
    hist_after = qwords(machine, HIST, HIST_SIZE)
    hist_deltas = deltas(hist_before, hist_after)
    for symbol in range(256):
        if hist_deltas[symbol] != want_hist[symbol]:
            diffs.append(f"the histogram symbol {symbol} moved by "
                         f"{hist_deltas[symbol]}, the model wants {want_hist[symbol]}")
            break
    totals_after = qwords(machine, TOTALS, TOTALS_SIZE)
    total_deltas = deltas(totals_before, totals_after)
    if total_deltas != list(want_totals):
        diffs.append(f"the totals moved by {total_deltas}, "
                         f"the model wants {list(want_totals)}")
    if machine.read(TABLE, TABLE_SIZE) != table_before:
        diffs.append("the code-length table changed under the run")
    if machine.read(case.buf, len(case.data)) != case.data:
        diffs.append("the buffer changed under the run")
    tail = machine.read(case.buf + len(case.data), GUARD_SIZE)
    if tail != bytes((GUARD_FILL,)) * GUARD_SIZE:
        diffs.append(f"the guard tail is {tail.hex()}")
    if got != want_eax:
        diffs.append(f"EAX left at {got:#x}, the model wants {want_eax:#x}")
    left = machine.mu.reg_read(UC_X86_REG_ESP)
    if left != FINAL_ESP:
        diffs.append(f"ESP left at {left:#x}, the model wants {FINAL_ESP:#x}")
    if machine.mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
        diffs.append(f"the run stopped at {machine.mu.reg_read(UC_X86_REG_EIP):#x}")
    ebx_want = KEEP_EBX + 1 if claim == "ebx_clobbered" else KEEP_EBX
    esi_want = KEEP_ESI + 1 if claim == "esi_clobbered" else KEEP_ESI
    edi_want = KEEP_EDI + 1 if claim == "edi_clobbered" else KEEP_EDI
    ebp_want = 1 if claim == "ebp_clobbered" else 0
    for register, wanted in ((UC_X86_REG_EBX, ebx_want), (UC_X86_REG_ESI, esi_want),
                             (UC_X86_REG_EDI, edi_want), (UC_X86_REG_EBP, ebp_want)):
        if machine.mu.reg_read(register) != wanted:
            diffs.append(f"register {register:#x} is {machine.mu.reg_read(register):#x}, "
                         f"the model wants {wanted:#x}")
    if diffs:
        raise CaseFailure("; ".join(diffs))


CLAIMS = (
    "raw_delta_wrong",
    "raw_delta_zero",
    "encoded_shift_wrong",
    "encoded_plus_two",
    "encoded_big_no_plus_one",
    "header_always_one",
    "header_always_two",
    "big_threshold_wrong",
    "hist_symbol_zero",
    "hist_count_wrong",
    "bits_missing_last",
    "zero_len_totals",
    "ebx_clobbered",
    "esi_clobbered",
    "edi_clobbered",
    "ebp_clobbered",
)


def fixed_cases(machine):
    """The cases that pin each part of the reading."""
    table = machine.read(TABLE, TABLE_SIZE)
    high = max(range(256), key=lambda b: table[b])
    length = table[high]
    # a mixed buffer whose bit total is not a multiple of 8
    mixed = bytearray(b"\x01\x02\x7f\x80\xff\xfe\x03")
    while bits_of(table, mixed) % 8 == 0:
        mixed.append(0x04)
    # the smallest run past the 0xf0 mark, and one just inside the window
    k_big = 300
    k_window = -((-1905) // length)
    return [
        Case(machine, mixed),                                   # the mixed buffer
        Case(machine, b""),                                     # a zero length
        Case(machine, bytes([high]) * k_big),                   # past the 0xf0 mark
        Case(machine, bytes([high]) * k_window),                # inside the window
        Case(machine, bytes([0xFF]) * 40),                      # a repeated high byte
        Case(machine, bytes([table.index(max(table))])),        # a single byte
        Case(machine, b"\x00\x55" * 12),                        # an alternating pair
    ]


def random_cases(rng, machine, count):
    """Random notes: random buffers and lengths."""
    cases = []
    for _ in range(count):
        length = rng.choice((0, 1, 2, rng.randrange(300)))
        if rng.random() < 0.3:
            data = bytes([rng.randrange(256)]) * length
        else:
            data = bytes(rng.randrange(256) for _ in range(length))
        cases.append(Case(machine, data))
    return cases[:count]


def describe(case):
    """One line naming the case, for a failure message."""
    return (f"length {len(case.data)}, {len(set(case.data))} distinct bytes, "
            f"head {case.data[:8].hex()}")


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=20261217)
    parser.add_argument("--count", type=int, default=40)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count <= 0:
        raise SystemExit("--count must be greater than 0")
    exe = args.exe
    if exe is None:
        env = os.environ.get("D2_GAME_EXE")
        exe = Path(env) if env else Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != GAME_SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")

    machine = emu.Emu(str(exe))
    table = machine.read(TABLE, TABLE_SIZE)
    cases = fixed_cases(machine)
    cases += random_cases(random.Random(args.seed), machine,
                          max(0, args.count - len(cases)))
    for index, case in enumerate(cases):
        try:
            verify(machine, case, table)
        except (CaseFailure, RuntimeError) as exc:
            raise SystemExit(f"case {index} failed: {describe(case)}: {exc}") from None
        if args.count <= 16:
            print(f"case {index} ok")
    print(f"ok: {len(cases)} cases for FUN_0040b130 huffman_stats_note")
    if args.mutation_check:
        for claim in CLAIMS:
            caught = None
            for index, case in enumerate(cases):
                try:
                    verify(machine, case, table, claim)
                except (CaseFailure, RuntimeError) as exc:
                    caught = f"case {index}: {exc}"
                    break
            if caught is None:
                raise SystemExit(f"UNCATCHED FUN_0040b130.{claim}")
            print(f"caught FUN_0040b130.{claim} — {caught}"[:190])
        print("mutants ok")


if __name__ == "__main__":
    main()