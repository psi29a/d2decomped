#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_0051e3d0 (send_id33_record) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python send_id33_record.py \
        --exe /path/to/game.exe --mutation-check

# gaps-runs: 0051e3d0

FUN_0051e3d0 is fastcall: ECX a source string, EDX a word (97 bytes,
0x51e3d0..0x51e430). Measured body:

1. The pair {EDX, 0} sits at ebp-0x110, eight bytes before the copy's
   buffer at ebp-0x108 (the bounded copy FUN_004135d0 writes there with
   size 0x104, cut at 0x103 bytes and NUL-terminated). The pair is below
   the buffer, so the copy never touches it.
2. The send FUN_0051c5c0 runs with packet id 0x33 in CL, ECX and EDX the
   pair address, and a stack length of copy_ret + 9 (LEA [ebp+eax-0x107]
   minus LEA [ebp-0x110] at 0x51e40b..0x51e412).
3. EAX is set to 1 and the cookie helper FUN_00681a48 runs last, preserving
   EAX; the function returns 1.

## The oracle

Each case plants a source string, an incoming EDX word and seeds the copy
answer; the copy, send and cookie calls are hooked to record their arguments
(the copy writes the truncated body plus NUL, so the send hook reads the
packet payload back out of the struct; the cookie hook preserves EAX). The
observations are EAX and the recorded calls. Mutants `copy_size_is_0x105`, `send_id_is_0x34`,
`length_formula_plus_one`, `pair_word_zeroed`, `pair_second_word_is_one`
and `tail_returns_one_without_helper` plant model faults; each is caught
at the default count and at `--count 1`.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_EAX, UC_X86_REG_ECX, UC_X86_REG_EDX

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
ADDR = 0x51E3D0
NAME = "send_id33_record"
COPY = 0x4135D0                  # bounded copy (dst, src, size), nstack 3
SEND = 0x51C5C0                  # bnet send: id in CL, pair in ECX/EDX, length on the stack
SEAL = 0x681A48                  # cookie helper; preserves EAX
COPY_SIZE = 0x104
LENGTH_ADDS = 9                  # copy_ret + 9 is the send length (ebp+eax-0x107 vs ebp-0x110)
LIMIT = 20000
STOCK = ("55" "8b ec" "81 ec 10 01 00 00" "a1 e0 9d 74 00" "33 c5" "89 45 fc"
         "68 04 01 00 00" "51" "8d 85 f8 fe ff ff" "50" "89 95 f0 fe ff ff"
         "c7 85 f4 fe ff ff 00" "00 00 00" "e8 cb 51 ef ff" "8d 8d f0 fe ff ff"
         "8d 84 05 f9 fe ff ff" "2b c1" "8b d1" "50" "b1 33" "e8 a2 e1 ff ff"
         "8b 4d fc" "33 cd" "b8 01 00 00 00" "e8 1b 36 16 00" "8b e5" "5d" "c3")


def stock_bytes(machine):
    """The body the model rebuilds, so a patched exe claims nothing."""
    want = bytes.fromhex(STOCK.replace(" ", ""))
    got = bytes(machine.read(ADDR, len(want)))
    if got != want:
        raise SystemExit(f"FUN_{ADDR:08x} does not carry the {len(want)} body this oracle "
                         f"reads: {got.hex()}")


class Rig:
    """One emulator with the copy, send and cookie calls hooked."""

    def __init__(self, exe):
        self.machine = machine = emu.Emu(exe)
        stock_bytes(machine)
        self.calls = []
        self.source = machine.alloc(0x300)
        self.copy_ret = 0

        def on_copy(e):
            size = e.arg(2) & 0xFFFFFFFF
            src = bytes(e.mu.mem_read(e.arg(1), 0x300)).split(b"\x00", 1)[0]
            body = src[:max(size - 1, 0)]
            e.mu.mem_write(e.arg(0), body + b"\x00")
            self.calls.append(("copy", body.decode("latin-1"), size))
            return self.copy_ret & 0xFFFFFFFF

        def on_send(e):
            ident = e.mu.reg_read(UC_X86_REG_ECX) & 0xFF
            pair = e.mu.reg_read(UC_X86_REG_EDX)
            payload = bytes(e.mu.mem_read(pair + 8, COPY_SIZE)).split(b"\x00", 1)[0]
            self.calls.append(("send", ident, e.r32(pair), e.r32(pair + 4),
                               e.arg(0) & 0xFFFFFFFF, payload.decode("latin-1")))
            return 0

        def on_seal(e):
            self.calls.append(("seal",))
            return e.mu.reg_read(UC_X86_REG_EAX) & 0xFFFFFFFF

        machine.hook(COPY, on_copy, 3)
        machine.hook(SEND, on_send, 1)
        machine.hook(SEAL, on_seal, 0)

    def run(self, case):
        (text, word, copy_ret) = case
        machine = self.machine
        self.calls = []
        self.copy_ret = copy_ret & 0xFFFFFFFF
        raw = text.encode()
        machine.mu.mem_write(self.source, raw + b"\x00")
        result = machine.call(ADDR, ecx=self.source, edx=word, limit=LIMIT)
        return {"eax": result & 0xFFFFFFFF, "calls": tuple(self.calls)}


def model(rig, case, mutation=None):
    """What FUN_0051e3d0 should leave: EAX and the recorded calls."""
    (text, word, copy_ret) = case
    size = 0x105 if mutation == "copy_size_is_0x105" else COPY_SIZE
    body = text.encode()[:max(size - 1, 0)].decode("latin-1")
    ident = 0x34 if mutation == "send_id_is_0x34" else 0x33
    pair0, pair1 = word & 0xFFFFFFFF, 0
    if mutation == "pair_word_zeroed":
        pair0 = 0
    if mutation == "pair_second_word_is_one":
        pair1 = 1
    length = ((copy_ret + LENGTH_ADDS)
              + (1 if mutation == "length_formula_plus_one" else 0)) & 0xFFFFFFFF
    calls = [("copy", body, size), ("send", ident, pair0, pair1, length, body)]
    eax = 1
    if mutation != "tail_returns_one_without_helper":
        calls.append(("seal",))
    return {"eax": eax, "calls": tuple(calls)}


def fixed_cases():
    """(the planted source string, the EDX word, the copy answer)."""
    return [
        ("HELLO", 0x1234_5678, 0x0120),        # short: the pair survives below it
        ("", 0xDEAD_BEEF, 0x00F8),             # empty source: one NUL at offset 0
        ("L" * 0x120, 0xABCD_0000, 0x0200),    # long: cut at 0x103 bytes
        ("X" * 0xF7, 0x0000_0000, 0x00F7),     # no cut needed, zero word kept
    ]


def random_case(rng):
    alphabet = "abcXYZ .-"
    length = rng.choice((0, rng.randrange(1, 0xF8), rng.randrange(0xF0, 0x141)))
    text = "".join(rng.choice(alphabet) for _ in range(length))
    return (text, rng.getrandbits(32), rng.getrandbits(32))


def check(rig, seed, count, mutation=None):
    """Run the fixed cases then random ones; return a message on the first difference."""
    rng = random.Random(seed)
    cases = fixed_cases()
    cases.extend(random_case(rng) for _ in range(max(0, count - len(cases))))
    rig.cases_run = len(cases)
    for number, case in enumerate(cases):
        got = rig.run(case)
        want = model(rig, case, mutation)
        for key in ("eax", "calls"):
            if got[key] != want[key]:
                return (f"case {number} FUN_{ADDR:08x} inputs={case!r} {key}: "
                        f"got={got[key]!r} want={want[key]!r}")
    return None


MUTATIONS = ("copy_size_is_0x105", "send_id_is_0x34", "length_formula_plus_one",
             "pair_word_zeroed", "pair_second_word_is_one",
             "tail_returns_one_without_helper")


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--count", type=int, default=1000)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count < 1:
        raise SystemExit("--count must be at least 1")
    exe = args.exe
    if exe is None:
        env = os.environ.get("D2_GAME_EXE")
        exe = Path(env) if env else Path(emu.data_path()) / "bin" / "game.exe"
    if not exe.exists():
        raise SystemExit(f"{exe} does not exist")
    if hashlib.sha256(exe.read_bytes()).hexdigest() != GAME_SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")
    rig = Rig(str(exe))
    difference = check(rig, args.seed, args.count)
    if difference:
        raise SystemExit(f"FAIL {difference}")
    print(f"ok: {rig.cases_run} cases for FUN_{ADDR:08x} {NAME}")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(rig, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught FUN_{ADDR:08x}.{mutation}: {caught[:140]}")


if __name__ == "__main__":
    main()