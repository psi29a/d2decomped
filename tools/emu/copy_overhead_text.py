# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify game.exe 1.14d's overhead text copy FUN_006611e0 (ret 8, two stack arguments).

    cd tools/emu
    (ulimit -v 8000000; timeout 300 .venv/bin/python -u copy_overhead_text.py \
        --exe ../../../deps/bin/game.exe --mutation-check)

# gaps-runs: 006611e0

FUN_006611e0 (`overhead_text_copy`) copies one NUL-terminated string out of a unit's
overhead text record and into a buffer of the caller (measured 2026-12-14). It takes
the record in the first stack argument and the buffer in the second, reads the bytes
at `record + 0x10`, and walks them one byte at a time: store, step, test, repeat, so
the terminating zero is stored as well and the loop leaves EAX one past it. The
distance is set up once as `buffer - (record + 0x10)` and added to the walking
pointer, which keeps the store loop position independent. Nothing bounds the copy and
no CRT helper is called.

Three call sites pass it (XrefsTo, 2026-12-14): `unit_overhead_send` (0x571620, the
record read out of the unit at +0xa4), the player text `FUN_004a0b30` (0x4a0bea) and
the object text `FUN_004a0d20` (0x4a0dd7); the last two both take the record from
`unit + 0xa4` and hand it a stack buffer they then read back. chat.md:58 already
describes the copy as the way the node's text reaches those two drawers.

The oracle builds records holding chosen byte strings, calls the real function and
compares three things against a model: the bytes the buffer holds after the call, the
guard bytes around the buffer (the copy stops at the terminator and writes no byte
beyond it) and the returned pointer.
"""
import argparse
import hashlib
import random
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
ADDR = 0x6611E0

RECORD_SIZE = 0x400
TEXT_OFF = 0x10
GUARD = 0x40
FILL = 0xA5
GUARD_BYTE = 0x5A


class CaseFailure(Exception):
    pass


class Case:
    """One record: the bytes at +0x10 (without the terminator) and a tail word."""

    def __init__(self, text, tail=0x11223344):
        self.text = bytes(text)
        self.tail = tail


def prepare(machine, case):
    """A record and a guarded buffer; returns (record, buffer)."""
    record = machine.alloc(RECORD_SIZE)
    machine.mu.mem_write(record, bytes([FILL]) * RECORD_SIZE)
    machine.w32(record + TEXT_OFF - 4, case.tail)
    machine.mu.mem_write(record + TEXT_OFF, case.text + b"\x00")
    room = GUARD + len(case.text) + 1 + GUARD
    buffer = machine.alloc(room)
    machine.mu.mem_write(buffer, bytes([GUARD_BYTE]) * room)
    return record, buffer + GUARD


def model(case):
    """What the real copy leaves behind: the text, its terminator, nothing else."""
    return case.text + b"\x00"


def describe(machine, record, buf):
    return (f"record {record:#x} text {machine.cstr(record + TEXT_OFF)!r}")


def verify(machine, record, buf, case, claim=None):
    """One real call against the model, or against a bent model when a claim is given."""
    ret = machine.call(ADDR, record, buf)
    truth = model(case)
    got = machine.read(buf, len(truth))
    beyond = machine.read(buf + len(truth), GUARD)
    source = machine.read(record + TEXT_OFF, len(truth))
    want, want_ret = truth, record + TEXT_OFF + len(truth)

    if claim == "terminator_not_copied":         # the walk would stop before storing the zero
        want = case.text
    elif claim == "source_offset_low":          # the walk would start at record + 0x0c
        want = machine.read(record + 0x0C, len(truth))
    elif claim == "source_offset_high":         # ... or at record + 0x14
        want = machine.read(record + 0x14, len(truth))
    elif claim == "source_offset_unit":         # ... or at the record base
        want = machine.read(record, len(truth))
    elif claim == "length_capped":              # the copy would stop after eight bytes
        want = machine.read(record + TEXT_OFF, min(len(truth), 8))
    elif claim == "copy_reversed":              # the bytes would land in the other order
        want = truth[::-1]
    elif claim == "buffer_shifted":             # the stores would start one byte further on
        got = machine.read(buf + 1, len(truth))
    elif claim == "source_rewritten":           # the record's own bytes would be cleared
        got, want = source, bytes(len(truth))
    elif claim == "tail_zeroed":                # the buffer past the zero would be cleared
        want, got = truth + bytes(GUARD), machine.read(buf, len(truth) + GUARD)
    elif claim == "one_byte_overrun":           # the copy would store one more zero
        want, got = truth + b"\x00", machine.read(buf, len(truth) + 1)
    elif claim == "returns_length":             # EAX would hold the byte count
        want_ret = len(truth)
    elif claim == "returns_buffer":             # EAX would hold the buffer pointer
        want_ret = buf
    elif claim == "returns_source_end":         # EAX would hold record + 0x10
        want_ret = record + TEXT_OFF
    elif claim is not None:
        raise ValueError(claim)

    if got != want:
        raise CaseFailure(
            f"{describe(machine, record, buf)}: real {got.hex()}, model wants {want.hex()}")
    if ret != want_ret:
        raise CaseFailure(
            f"{describe(machine, record, buf)}: real return {ret:#x}, model wants {want_ret:#x}")
    if beyond != bytes([GUARD_BYTE]) * GUARD:
        raise CaseFailure(
            f"{describe(machine, record, buf)}: the guard after the copy moved to {beyond.hex()}")
    return ret


FIXED = (
    Case(b""),                                   # an empty text stores its zero and nothing more
    Case(b"X"),                                  # a one-byte text
    Case(b"hi"),
    Case(b"12345"),
    Case(b"Overhead"),
    Case(b"\xff\xfe\x80\x01"),                   # high bytes travel unchanged
    Case(bytes(range(1, 64))),                   # 63 bytes, past the first dword
    Case(b"A" * 200),                            # a long text, no bound in the loop
    Case(bytes((i * 7 + 3) & 0xFF or 1 for i in range(120))),   # varied bytes, none zero
)

CLAIMS = (
    "terminator_not_copied",
    "source_offset_low",
    "source_offset_high",
    "source_offset_unit",
    "length_capped",
    "copy_reversed",
    "buffer_shifted",
    "source_rewritten",
    "tail_zeroed",
    "one_byte_overrun",
    "returns_length",
    "returns_buffer",
    "returns_source_end",
)


def build(machine, seed, rng):
    """A random text: a length, then bytes kept away from zero."""
    kind = rng.randrange(4)
    length = rng.randrange(0, 260)
    if kind == 0:
        body = bytes(rng.randrange(1, 256) for _ in range(length))
    elif kind == 1:
        body = bytes([rng.choice((0x01, 0x7F, 0x80, 0xFF))]) * length
    elif kind == 2:
        body = bytes((0x41 + (i % 26)) for i in range(length))
    else:
        body = bytes(rng.choice(b"0123456789-+. ") for _ in range(length))
    return Case(body, rng.getrandbits(32))


def main():
    parser = argparse.ArgumentParser(description="the overhead text copy")
    parser.add_argument("--exe", default="../../../deps/bin/game.exe")
    parser.add_argument("--count", type=int, default=32)
    parser.add_argument("--seed", type=int, default=20261214)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()

    exe = Path(args.exe)
    if not exe.exists():
        raise SystemExit(f"no {exe}")
    digest = hashlib.sha256(exe.read_bytes()).hexdigest()
    if digest != GAME_SHA256:
        raise SystemExit(f"unexpected game.exe ({digest})")

    machine = emu.Emu(str(exe))

    made = 0
    for case in FIXED:
        record, buf = prepare(machine, case)
        try:
            verify(machine, record, buf, case)
        except CaseFailure as err:
            raise SystemExit(f"fixed case failed: {err}") from None
        made += 1
    rng = random.Random(args.seed)
    while made < args.count:
        case = build(machine, args.seed + made, rng)
        record, buf = prepare(machine, case)
        try:
            verify(machine, record, buf, case)
        except CaseFailure as err:
            raise SystemExit(f"random case failed (seed {args.seed + made}): {err}") from None
        made += 1
    print(f"ok: {made} cases for FUN_006611e0 overhead_text_copy")

    if args.mutation_check:
        for claim in CLAIMS:
            caught = False
            note = ""
            for probe in range(40):
                case = FIXED[probe % len(FIXED)]
                record, buf = prepare(machine, case)
                try:
                    verify(machine, record, buf, case, claim)
                except CaseFailure as err:
                    caught = True
                    note = str(err)
                    break
            if not caught:
                raise SystemExit(f"mutant {claim} was not caught")
            print(f"caught FUN_006611e0.{claim} — {note}")
        print("mutants ok")


if __name__ == "__main__":
    main()