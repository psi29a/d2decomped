# SPDX-License-Identifier: GPL-3.0-or-later
"""The 0x6c5cf0 PCX run-length decode of game.exe 1.14d, against a model
transcribed from its disassembly.

Run: cd tools/emu && .venv/bin/python pcx_rle_decode.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: 006c5cf0

`FUN_006c5cf0` (0x6c5cf0..0x6c5e84, `RET 0x10`) decodes PCX run-length bytes into a
destination it is given in registers:

    006c5cf7  MOV ebx,[EBP + 8]          ; the source bytes; EDI = ECX the destination and EAX its length
    006c5cfe  LEA ecx,[edi + eax]        ; ... while EDX is the source's own length
    006c5d01  LEA eax,[ebx + edx]
    006c5d04  MOV edx,[EBP + 0x14]       ; from here EDX is the byte stride of one pixel
    006c5d07  MOV [ebp - 0x20],eax       ; the source runs to its own end, and a null destination leaves
    006c5d0d  IMUL eax,[EBP + 0xc]       ; one plane cycle is `width x stride` bytes (the width word)
    006c5d17  LEA eax,[edx - 1]          ; the row starts at stride - 1 and counts down per pixel
    006c5d3c  MOVZX eax,byte ptr [ebx]   ; a control byte below 0xc0 is one literal pixel ...
    006c5d42  CMP al,0xc0
    006c5d47  JB  0x6c5e87               ; ... 0xc0 and above a run of (b & 0x3f) copies of the next byte
    006c5d4d  AND eax,0x3f
    006c5d58  MOV [ebp - 0xc],ebx        ; ... clamped to the bytes still in the destination
    006c5e91  CMP ebx,1 / 3              ; a stride of one hands its copies to the CRT memset and tests
    006c5ddc  IMUL ecx,edx               ; ... nothing; three has its own loop and anything else steps by
                                         ; the stride, and both clamp their writes to the bytes left on
    006c5eac  ADD esi,1                  ; the pixel index moves on for every decoded pixel, and at `line`
    006c5eb7  SUB dword ptr [ebp - 8],1   ; ... pixels the row counts down and a plane cycle starts: width x
                                         ; stride bytes further on (the tail reloads EDX with the stride)

So every decoded pixel goes to `pixel index x stride + row` of the destination, the row
counting down inside one plane cycle; a literal writes only while the index is under the
width word, and a run repeats its byte for as many pixels as fit, wrapping the index at
the line word and moving the destination on at every plane cycle. The two callers are the
PCX loaders `FUN_006c6790` (storm-bmp.md "PCX, `FUN_006c6790`", the call at 0x6c68e8) and
`FUN_006c6990` (the call at 0x6c6a27), which pass a line of their own; names.tsv has this
function as `pcx_rle_decode`.

Nothing is hooked: the decoder's only callee is `FUN_00681ef0`, the CRT memset of the
stride-one arm, and it runs as game.exe wrote it. The destination sits in a block the oracle
fills with one byte value, so every store this model predicts lands where the run puts it
and everything else stays that fill. The whole 0x300-byte span (the block and the tail past
it) is read back and compared: a stride-one run's memset has no destination clamp and can
write past the destination word, and the model raises instead of dropping a store outside it.

## The oracle

Named cases cover both control-byte arms, all the strides, an index that reaches the line
word, a destination shorter than the decode and a destination of none at all; random cases
fill to `--count`, the line word landing above the width word now and then, which is where
a run's wrap back into the line is the only thing that keeps its pixels in the plane.
`--mutation-check` plants one defect at a time in the model and requires each of them to be
caught. Checks game.exe only.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu

FUNC = 0x6C5CF0
NAME = "pcx_rle_decode"
STOCK = bytes.fromhex("558BEC83EC20538B")           # push ebp; mov ebp,esp; sub esp,0x20; push ebx
LITERAL_AT = 0xC0                           # a control byte at 0xc0 or above is a run
RUN_MASK = 0x3F                             # ... of (b & 0x3f) copies of the next byte
MEMSET = 0x681EF0                           # the CRT memset of the stride-one arm, left as game.exe wrote it
BLOCK = 0x100                               # the block both sides start from
SPAN = 0x300                                # read back whole: the block plus the tail a stride-one run can run past it
RUN_STEPS = 512                             # a bound on one run's inner loop, far past its own RUN_MASK
LEFT_PAD = 0x20                             # room below the destination for a store under it
FILL = 0xA5                                 # the byte everything starts as
CALL_LIMIT = 400000
GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"


class CaseFailure(Exception):
    """One case that does not match the model."""


def _encode(rng, length):
    """PCX run-length bytes: literals and runs mixed, with runs of every length."""
    out = bytearray()
    while len(out) < length:
        if rng.random() < 0.4:
            out.append(rng.randrange(LITERAL_AT))
            out.append(rng.randrange(0x100))
        else:
            out.append(LITERAL_AT + rng.choice((0, 1, 2, 5, RUN_MASK)))
            out.append(rng.randrange(0x100))
    return bytes(out)


class Block:
    """The destination block as one side or the other leaves it."""

    def __init__(self, size=SPAN):
        self.data = bytearray([FILL]) * 0
        self.data = bytearray([FILL] * size)

    def store(self, offset, value):
        at = LEFT_PAD + offset
        if not 0 <= at < len(self.data):
            raise CaseFailure(f"a store at destination offset {offset:#x} lands outside the observed "
                              f"{len(self.data) - LEFT_PAD:#x}-byte destination")
        self.data[at] = value & 0xFF
        return True


class Rig:
    """One emulator for many runs; nothing is hooked."""

    def __init__(self, machine):
        self.machine = machine
        head = bytes(machine.read(FUNC, len(STOCK)))
        if head != STOCK:
            raise CaseFailure(f"FUN_{FUNC:08x} does not open with the {head.hex()} this oracle reads")
        self.source = machine.alloc(BLOCK)
        self.block = machine.alloc(SPAN)
        self.destination = self.block + LEFT_PAD

    def run(self, cfg):
        """The block after the run, as game.exe left it."""
        machine = self.machine
        machine.mu.mem_write(self.source, bytes(cfg["source"]) + bytes([FILL]) * (BLOCK - len(cfg["source"])))
        machine.mu.mem_write(self.block, bytes([FILL]) * SPAN)
        machine.call(FUNC, self.source, cfg["width"], cfg["line"], cfg["stride"],
                     ecx=self.destination, edx=cfg["source_len"], regs={"eax": cfg["dest_len"]},
                     limit=CALL_LIMIT)
        return bytes(machine.read(self.block, SPAN))


def model(cfg, claim=None):
    """The block after the run, as the disassembly says."""
    source = cfg["source"]
    source_end = cfg["source_len"]
    dest_end = cfg["dest_len"]
    width = cfg["width"]
    line = cfg["line"]
    stride = cfg["stride"]
    threshold = LITERAL_AT + (1 if claim == "literal_threshold_wrong" else 0)
    mask = RUN_MASK - (1 if claim == "run_mask_wrong" else 0)

    out = Block()
    distance = 0                                        # EDI, relative to the destination
    index = 0                                           # ESI, the pixel index
    row = stride - (0 if claim == "row_start_wrong" else 1)
    cycle = width * stride                              # [EBP-0x18], one plane cycle
    if claim == "cycle_ignores_stride":
        cycle = width
    elif claim == "cycle_one_long":
        cycle += 1
    source_at = 0

    if distance >= dest_end and claim != "entry_guard_dropped":
        return bytes(out.data)

    def plane(left=None):
        """One plane cycle: on by `width x stride`, the row back to its start."""
        nonlocal distance, row
        distance += cycle
        if left is not None:
            left[0] -= cycle
        row = stride - 1

    def finished():
        """The outer loop's own test: the destination still has room for a pixel."""
        return distance + index >= dest_end and claim != "outer_guard_dropped"

    while True:
        if source_at >= source_end:
            break
        control = source[source_at]
        source_at += 1

        if control < threshold:
            # ---- one literal pixel -------------------------------------------------
            if index < width or claim == "width_guard_dropped":
                step = width if claim == "literal_stride_from_width" else stride
                offset = index * step + row + distance
                if claim == "literal_row_dropped":
                    offset = index * step + distance
                if stride == 1:
                    out.store(offset, control)          # that arm has no test of its own ...
                elif offset < dest_end:
                    out.store(offset, control)          # ... the other two do
            index += 1
            if index >= line:
                index -= line
                row -= 1
                if row < 0 and claim != "literal_plane_stalled":
                    plane()

            if finished():
                break
            continue

        # ---- a run ------------------------------------------------------------------
        count = control & mask
        room = dest_end - distance
        remaining = count if count < room else room
        if claim == "run_clamp_dropped":
            remaining = count
        value = source[source_at] if source_at < len(source) else FILL
        if claim == "source_value_one_short":
            value = source[source_at - 1] if source_at else FILL
        source_at += 1
        left = [dest_end - distance]                    # [EBP-0x10], the bytes still in the destination

        # A run is at most RUN_MASK pixels, and every pass spends one, so a real run reaches this many
        # passes only if it never leaves. The bound stands for a mutant that leaves none of its writes to spend.
        steps = RUN_STEPS
        while True:
            if steps == 0:
                break
            steps -= 1
            if index >= width and claim != "prewrite_wrap_dropped":
                take = remaining if remaining < line - index else line - index
                index += take
                if index >= line:
                    index -= line
                    row -= 1
                    if row < 0:
                        plane(left)
                remaining -= take                  # and the run leaves when that used it up
                if remaining == 0:
                    break

            writes = min(remaining, width - index)
            if claim == "write_room_dropped":
                writes = remaining
            step = stride
            start = index * step + (row if claim != "run_row_dropped" else 0) + distance
            bytes_wanted = writes * step
            if step == 1:
                # the one-byte arm hands its copies to the CRT's memset, and clamps them with nothing
                end = start + bytes_wanted
            else:
                limit = min(bytes_wanted, left[0]) if claim != "write_clamp_left_dropped" else bytes_wanted
                end = start + limit
            position = start
            while position < end:
                out.store(position, value)
                position += step

            index += writes
            if index >= line and claim != "postwrite_wrap_dropped":
                index -= line
                row -= 1
                if row < 0:
                    plane(left)
            remaining -= writes
            if remaining == 0:
                break
        if finished():
            break

    return bytes(out.data)


def _literal_bytes(count):
    """`count` literal pixels of an increasing byte."""
    return bytes(byte for index in range(count) for byte in (0x10 + index, 0x30 + index))


def _run_bytes(runs, value):
    """One run per entry of `runs`, each of `value`."""
    return bytes(byte for length in runs for byte in (0xC0 + length, value))


NAMED_CASES = (
    ("a literal at every stride", dict(source=b"\x41\x11\x42\x22\x43\x33", source_len=6,
                                      width=8, line=8, stride=1, dest_len=BLOCK - LEFT_PAD)),
    ("a run of five literals' worth", dict(source=bytes([0xC5, 0x7E]), source_len=2,
                                           width=8, line=8, stride=4, dest_len=BLOCK - LEFT_PAD)),
    ("the pixel index reaches the line word", dict(source=_literal_bytes(6), source_len=12,
                                                   width=3, line=3, stride=2, dest_len=BLOCK - LEFT_PAD)),
    ("a line above the width with a stride of four", dict(source=_literal_bytes(5) + bytes([0xC2, 0x9A]),
                                                          source_len=12, width=2, line=4, stride=4,
                                                          dest_len=BLOCK - LEFT_PAD)),
    ("a destination shorter than the decode", dict(source=_run_bytes((3, 4, 5), 0x7F), source_len=6,
                                                   width=6, line=6, stride=2, dest_len=5)),
    ("a destination of none at all", dict(source=_run_bytes((2,), 2), source_len=4,
                                          width=4, line=4, stride=1, dest_len=0)),
    ("a run at the very end of the source", dict(source=b"\x41\xC3\x7F", source_len=3,
                                                 width=9, line=9, stride=3, dest_len=BLOCK - LEFT_PAD)),
    ("a run whose length is clamped by the destination", dict(source=bytes([0xC0, 0x5A] + [0xC0, 0x2B]),
                                                              source_len=4, width=7, line=7, stride=1,
                                                              dest_len=3)),
    ("the index wrapping on a plane cycle", dict(source=_literal_bytes(9), source_len=18,
                                                 width=4, line=4, stride=1, dest_len=BLOCK - LEFT_PAD)),
    ("stride zero", dict(source=b"\x41\x42\xC1\x33", source_len=4, width=4, line=4, stride=0,
                         dest_len=BLOCK - LEFT_PAD)),
    ("a control byte of its own", dict(source=bytes([0xC0, 0x11, 0x44]), source_len=3,
                                       width=5, line=5, stride=2, dest_len=BLOCK - LEFT_PAD)),
    ("the decode stops on a null destination with bytes to spare",
     dict(source=_literal_bytes(4), source_len=8, width=4, line=4, stride=1, dest_len=-4)),
)


def build(rig, seed, **overrides):
    """A case: the encoded bytes and the three counts."""
    rng = random.Random(seed)
    cfg = {"seed": seed}
    cfg.update(overrides)
    width = rng.choice((1, 2, 3, 4, 6, 9))
    cfg.setdefault("source", _encode(rng, rng.randrange(4, 60)))
    cfg.setdefault("source_len", len(cfg["source"]))
    # the source allocation is FILL past its length, which is what a read there answers
    cfg["source"] = bytes(cfg["source"]) + bytes([FILL]) * max(0, cfg["source_len"] - len(cfg["source"]))
    # the line word sits at or under the width most of the time, and a pixel above it sometimes: that is
    # where the run's wrap back into the line earns its keep
    cfg.setdefault("width", width)
    cfg.setdefault("line", rng.choice(range(1, width + 2)) if width else 1)
    cfg.setdefault("stride", rng.choice((0, 1, 2, 3, 4)))
    cfg.setdefault("dest_len", rng.choice((0, 1, 5, BLOCK - LEFT_PAD, BLOCK - LEFT_PAD)))
    return cfg


CLAIMS = ("outer_guard_dropped", "literal_threshold_wrong", "run_mask_wrong", "width_guard_dropped", "literal_row_dropped",
          "literal_stride_from_width", "literal_plane_stalled",
          "run_clamp_dropped", "source_value_one_short", "write_room_dropped",
          "write_clamp_left_dropped", "run_row_dropped", "prewrite_wrap_dropped",
          "postwrite_wrap_dropped", "row_start_wrong", "cycle_ignores_stride", "cycle_one_long",
          "entry_guard_dropped")


def verify(rig, cfg, claim=None):
    """One case against the model."""
    wanted = model(cfg, claim)
    got = rig.run(cfg)
    if got == wanted:
        return
    differing = next((i for i, pair in enumerate(zip(got, wanted, strict=False)) if pair[0] != pair[1]), None)
    at = None if differing is None else f"{differing:#x} is {got[differing]:#02x}, want {wanted[differing]:#02x}"
    raise CaseFailure(f"the block differs{'' if at is None else ' at offset ' + at}")


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--count", type=int, default=40)
    parser.add_argument("--seed", type=int, default=20261223)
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
    rig = Rig(machine)

    made = 0
    for name, overrides in NAMED_CASES:
        try:
            verify(rig, build(rig, args.seed + made, **overrides))
        except CaseFailure as err:
            raise SystemExit(f"named case {name} failed: {err}") from None
        made += 1
    while made < args.count:
        try:
            verify(rig, build(rig, args.seed + made))
        except CaseFailure as err:
            raise SystemExit(f"random case {made} failed: {err}") from None
        made += 1
    print(f"ok: {made} cases for FUN_{FUNC:08x} {NAME}")

    if args.mutation_check:
        for claim in CLAIMS:
            caught = False
            for index, (_label, overrides) in enumerate(NAMED_CASES):
                try:
                    verify(rig, build(rig, args.seed + 900000 + index, **overrides), claim=claim)
                except CaseFailure:
                    caught = True
                    break
            probe = 0
            while not caught and probe < 80:
                try:
                    verify(rig, build(rig, args.seed + 9000 + probe), claim=claim)
                except CaseFailure:
                    caught = True
                    break
                probe += 1
            if not caught:
                raise SystemExit(f"mutant {claim} was not caught")
            print(f"caught FUN_{FUNC:08x}.{claim}")
        print("mutants ok")


if __name__ == "__main__":
    main()