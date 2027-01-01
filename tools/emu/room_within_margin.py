# SPDX-License-Identifier: GPL-3.0-or-later
r"""Verify FUN_00641930 (room_within_margin) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python room_within_margin.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 00641930

FUN_00641930(room, y in EAX, x in EDX, margin in EDI) answers 1 when a room's
rect is near the test point and 0 when it lies beyond the margin on an axis.
It is the same reading as `room_reach_test` (FUN_004c5bd0, frontier-ring.md:124)
and its two callers walk rooms for the client's view (replaced.tsv; drlg.md
"The unit walk"): FUN_00641cb0 at `0x641d07` and an unnamed block at `0x641a74`
(XrefsTo measured 2026-12-26), and both plant EDI = 2 before the call, so the
margin's source drlg.md left untraced is that immediate. Its body:

- copies the room's rect through FUN_00619730 (link-portal-coords.md: the
  eight dwords at room +0x4c, {x, y, w, h} first; a null room zeroes them);
- answers 0 only when x + margin < left and x - margin > left + width, or
  y + margin < top and y - margin > top + height - every comparison signed
  with the sums wrapping (missiles.md:93 documents it as "rejects a room whose
  rectangle lies beyond a margin from the test point"). With non-negative spans
  and a margin of at least 0 neither pair can hold, which is why the callers'
  rooms are admitted unless coordinates wrap;
- restores EBX / ESI and leaves EDI untouched.

The oracle runs the whole function for real - FUN_00619730 included, no hook -
over a planted room block, and compares the answer in EAX against a signed
model of that formula, with the register and stack invariants of every case.
Fixed cases cover an inside point, one axis' reject through a negative span,
the same on the other axis, a single failed conjunct, a null room under a
negative margin (which does reject) and a wrapped sum where signed and
unsigned orderings part ways; random cases re-roll them. Every mutation must
be caught by a fixed case, so `--count 1` proves the same thing as the default
run.

No MPQs are read.
"""
import argparse
import hashlib
import os
import random
import struct
from collections import namedtuple
from pathlib import Path

from unicorn.x86_const import (UC_X86_REG_EBX, UC_X86_REG_EIP, UC_X86_REG_EDI,
                               UC_X86_REG_ESI, UC_X86_REG_ESP)

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
ADDR = 0x641930                # the room-near test itself
ROOM_RECT = 0x4C               # room +0x4c: {x, y, w, h} then four more dwords (act1-end.md:790)
KEEP_EBX = 0x40000011          # register sentinels the run must restore
KEEP_ESI = 0x60000033
BLOCK = 0x80                   # sentinel-filled room block; +0x4c holds the rect
FILL = 0xA7                    # the room's filler byte, never a rect value below
MASK = 0xFFFFFFFF
LIMIT = 100_000

MUTATIONS = (
    "the_comparisons_are_unsigned",       # every ordering compares the raw dwords unsigned
    "the_axes_are_swapped",               # EAX is tested against x/w and EDX against y/h
    "the_x_reject_uses_or",               # one failed conjunct on x already rejects
    "the_margin_sign_is_flipped",         # the margin adds below and subtracts above, swapped
    "the_answer_is_inverted",             # near answers 0 and far answers 1
    "the_null_room_always_passes",        # a null room's zero rect never rejects
)

Case = namedtuple("Case", "px qx margin rect")


class Budget(Exception):
    """The guest ran out of instruction budget before its return stub."""


def s32(value):
    """A raw dword read as the signed integer the comparisons see."""
    return ((value + 0x8000_0000) & MASK) - 0x8000_0000


def model(case, mutation):
    """The answer under a mutation; the real flow is the no-mutation path."""
    rect = (0, 0, 0, 0) if case.rect is None else case.rect
    if mutation == "the_null_room_always_passes" and case.rect is None:
        return 1
    left, top, width, height = (s32(v) for v in rect)
    margin = -s32(case.margin) if mutation == "the_margin_sign_is_flipped" else s32(case.margin)
    signed = mutation != "the_comparisons_are_unsigned"
    # EDX is tested against x / width and EAX against y / height; the swap mutant trades them
    low_a, base_a, span_a = (case.qx, left, width) if mutation != "the_axes_are_swapped" \
        else (case.px, left, width)
    low_b, base_b, span_b = (case.px, top, height) if mutation != "the_axes_are_swapped" \
        else (case.qx, top, height)
    below_a, above_a = _axis(s32(low_a), margin, base_a, span_a, signed,
                             mutation == "the_x_reject_uses_or")
    below_b, above_b = _axis(s32(low_b), margin, base_b, span_b, signed, False)
    answer = 0 if (below_a and above_a) or (below_b and above_b) else 1
    return answer ^ (1 if mutation == "the_answer_is_inverted" else 0)


def _axis(low, margin, base, span, signed, either):
    """One axis' two conjuncts under the comparison reading a mutation picks;
    the sums wrap like the CPU's."""
    down, up, far = s32(low + margin), s32(low - margin), s32(base + span)
    if signed:
        first, second = down < base, up > far
    else:
        first, second = (down & MASK) < (base & MASK), (up & MASK) > (far & MASK)
    return ((first or second) if either else first), second


class Rig:
    """One emulated game.exe; the function and FUN_00619730 run for real."""

    def __init__(self, machine):
        self.machine = machine
        self.room_addr = machine.alloc(BLOCK)

    def run(self, case):
        """One call against the real code. Returns every observation."""
        machine = self.machine
        mu = machine.mu
        rect_words = struct.pack("<IIII", *((v & MASK) for v in (case.rect or (0, 0, 0, 0))))
        pre = bytes((FILL,)) * ROOM_RECT + rect_words + bytes((FILL,)) * (BLOCK - ROOM_RECT - 16)
        mu.mem_write(self.room_addr, pre)
        try:
            ret = machine.call(ADDR, ecx=self.room_addr if case.rect is not None else 0,
                               edx=case.qx & MASK,
                               regs={"eax": case.px & MASK, "edi": case.margin & MASK,
                                     "ebx": KEEP_EBX, "esi": KEEP_ESI},
                               limit=LIMIT)
        except RuntimeError as err:
            raise Budget(str(err)) from None
        if mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
            raise Budget("the call did not stop at the return stub")
        return {
            "answer": ret & MASK,
            "room_ok": machine.read(self.room_addr, BLOCK) == pre,
            "ebx": mu.reg_read(UC_X86_REG_EBX),
            "esi": mu.reg_read(UC_X86_REG_ESI),
            "edi": mu.reg_read(UC_X86_REG_EDI),
            "esp_ok": mu.reg_read(UC_X86_REG_ESP) == emu.STACK + emu.STACK_SIZE - 0x1000,
        }


def compare(number, case, got, mutation):
    """The answer and the invariants against the model's. Raises on first difference."""
    want = model(case, mutation)
    if got["answer"] != want:
        raise SystemExit(f"case {number}: answer {got['answer']}, model {want}")
    if not got["room_ok"]:
        raise SystemExit(f"case {number}: the room block was written")
    for name, keep in (("ebx", KEEP_EBX), ("esi", KEEP_ESI), ("edi", case.margin & MASK)):
        if got[name] != keep:
            raise SystemExit(f"case {number}: {name} is {got[name]:#x}, expected {keep:#x}")
    if not got["esp_ok"]:
        raise SystemExit(f"case {number}: the stack pointer did not come back")


def fixed_cases(rig):
    return [
        # a point inside an ordinary rect: near on both axes
        Case(35, 25, 2, (10, 20, 40, 30)),
        # EDX beyond x through a negative width: q + 2 < 100 and q - 2 > 90
        Case(35, 95, 2, (100, 20, -10, 30)),
        # EAX beyond y through a negative height: p + 2 < 100 and p - 2 > 90
        Case(95, 25, 2, (10, 100, 40, -10)),
        # only the first conjunct holds on x: q far below, still under left + width
        Case(35, 50, 2, (100, 20, -10, 30)),
        # a null room zeroes its rect; with a negative margin EAX rejects
        Case(-1, 7, -4, None),
        # a wrapped x span: signed near, the unsigned reading beyond
        Case(35, 10, 2, (0x80000001, 20, 0x7FFFFFFF, 30)),
    ]


def random_case(rng, rig):
    """Random points, margins and rects, negative spans and wrap values included."""
    def value():
        return rng.choice([rng.randrange(-200, 200), rng.randrange(1 << 32)])

    rect = None if rng.random() < 0.1 else tuple(value() for _ in range(4))
    return Case(value(), value(), rng.choice([2, 2, -4, rng.randrange(-8, 9)]), rect)


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=20261227)
    parser.add_argument("--count", type=int, default=300)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count <= 0:
        raise SystemExit("--count must be greater than 0 (the fixed cases always run)")

    exe = args.exe
    if exe is None:
        env = os.environ.get("D2_GAME_EXE")
        exe = Path(env) if env else Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != GAME_SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")

    machine = emu.Emu(str(exe))
    rig = Rig(machine)
    fixed = fixed_cases(rig)
    rng = random.Random(args.seed)
    cases = list(fixed) + [random_case(rng, rig) for _ in range(max(args.count - len(fixed), 0))]

    def check(number, case, mutation):
        compare(number, case, rig.run(case), mutation)

    for number, case in enumerate(cases):
        check(number, case, None)
    print(f"ok: {len(cases)} cases for FUN_{ADDR:08x} (room_within_margin)")

    if args.mutation_check:
        caught = 0
        for mutation in MUTATIONS:
            bad = None
            for number, case in enumerate(cases):
                try:
                    check(number, case, mutation)
                except Budget as err:
                    raise SystemExit(f"FAIL {err}") from None
                except SystemExit as err:
                    bad = str(err)
                    break
            if bad is None:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            caught += 1
            print(f"caught FUN_{ADDR:08x}.{mutation}: {bad}")
        print(f"ok: {caught} mutations caught for FUN_{ADDR:08x}")


if __name__ == "__main__":
    main()