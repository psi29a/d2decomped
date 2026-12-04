# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_00402fe0 (entry_table_zero) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python entry_table_zero.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 00402fe0

FUN_00402fe0 zeroes a table of 256 entries at the base pointer in EAX, with
the entries spaced 0x228 bytes apart; plain `RET`, no return value used.
Per entry k (P = base + 4 + k * 0x228, X = P + 0x212) it stores zeros at:

* the dword at P;
* dwords at X-0x20e (= base+8+k*stride), X-0xa, X-6; words at X-2 and X;
  dwords at X+2, X+6, X+0xa, X+0xe and X+0x12 (the MOV block, 0x402ff2..0x403013);
* the bytes at X-0x20a (= base+12+k*stride) and X-0x10a (MOV byte, 0x403016
  and 0x40301c).

The only caller in the image is FUN_00402ee0, which passes a stack scratch
area in EAX. The oracle fills the whole span behind guard regions on both
sides with a nonzero pattern, calls the function with the base in EAX and
requires the whole allocation to match the model. `--mutation-check` plants
one defect at a time in the model and requires the real code to disagree
with each defective model (a caught mutation).
"""
import argparse
import hashlib
import os
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
ADDR = 0x402FE0
STRIDE = 0x228
ENTRIES = 256
GUARD = 128          # guard bytes on each side of the table, so a bad write is visible
SLACK = 0x600        # trailing slack: mutants with a wrong stride still stay inside it


def span_end():
    """One past the last zeroed byte (entry 255's R + 0x16)."""
    return 4 + (ENTRIES - 1) * STRIDE + 0x212 + 0x16


def model(initial, mutation, base_off=0):
    """The expected allocation after the call, with an optional planted defect.

    `initial` is the whole allocation (guards included) and `base_off` is the
    index of the table base inside it; zeroing order does not matter because
    every write stores zeros.
    """
    out = bytearray(initial)
    head_shift = 4 if mutation == "head_offset" else 0        # bug: entries start at the base
    stride = STRIDE + 2 if mutation == "stride_wrong" else STRIDE

    last = ENTRIES - 1 if mutation == "skip_last_entry" else ENTRIES   # bug: one entry short

    for k in range(last):
        p = base_off + 4 + head_shift + k * stride
        x = p + 0x212

        def put(offset, width):
            for i in range(offset, min(offset + width, len(out))):
                out[i] = 0

        put(p, 4)
        if mutation == "dwords_at_r_minus":                    # bug: only the X-0xa/-6 dwords
            put(x - 0xa, 4)
            put(x - 0x6, 4)
        else:
            for d in (-0x20e, -0xa, -0x6):
                put(x + d, 4)
        if mutation == "word_store_as_byte":                   # bug: the two word stores are bytes
            put(x - 1, 1)
            put(x, 1)
        else:
            put(x - 2, 2)
            put(x, 2)
        for d in (2, 6, 0xa, 0xe, 0x12):
            if mutation == "drop_last_dword" and d == 0x12:     # bug: the X+0x12 store is missing
                continue
            put(x + d, 4)
        if mutation not in ("word_store_as_byte",):
            put(x - 0x20a, 1)
            put(x - 0x10a, 1)
    return bytes(out)


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    exe = args.exe
    if exe is None:
        env = os.environ.get("D2_GAME_EXE")
        exe = Path(env) if env else Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != GAME_SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")

    size = span_end() + SLACK
    initial = bytes((i * 37 + 11) & 0xFF for i in range(size))   # nonzero everywhere
    padded = b"\xab" * GUARD + initial + b"\xab" * GUARD

    machine = emu.Emu(str(exe))

    def real_output():
        buf = machine.alloc(len(padded))
        machine.mu.mem_write(buf, padded)
        machine.call(ADDR, regs={"EAX": buf + GUARD}, limit=1_000_000)
        return machine.read(buf, len(padded))

    real = real_output()
    want = model(bytearray(padded), None, base_off=GUARD)
    if real != want:
        index = next(i for i, (g, w) in enumerate(zip(real, want)) if g != w)
        raise SystemExit(f"first difference at index {index - GUARD} "
                        f"(want={want[index]:#x}, got={real[index]:#x})")
    print("ok: FUN_00402fe0 zeroes a 256-entry x 0x228 table (span "
          f"{size:#x} bytes)")

    if args.mutation_check:
        for mutation in (
                "skip_last_entry", "stride_wrong", "head_offset",
                "drop_last_dword", "dwords_at_r_minus", "word_store_as_byte"):
            bad = model(bytearray(padded), mutation, base_off=GUARD)
            if real == bad:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught {mutation}")


if __name__ == "__main__":
    main()