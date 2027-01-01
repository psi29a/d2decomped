# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_0067a9f0 (path_corner_points) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python path_corner_points.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 0067a9f0

FUN_0067a9f0 takes the path struct in ECX (a plain `ret`; its only caller is
the wrapper FUN_0067aaa0 at 0x67ace2) and a node in EAX. It walks the chain
through +0x14 towards the root, comparing each node's word pair at +8/+0xa
with its successor's as zero-extended words: the step is node minus next, a
32-bit difference of two 16-bit readings. A step equal to the previous one is
skipped — the sentinel (-2, -2) can swallow the first point — otherwise the
node's own packed coordinate dword goes into a stack block growing downward
from EBP-0x14, at most 78 points (the loop guard stops at count >= 0x4e).
A count below 2 or above 77 answers 0; a count in between copies the block to
[[path+0x30]+0x9c] through FUN_006829c0 — the copy's source is the bottom of
the block, so the path points land root end first — and answers the count
(drlg.md:2376).

The oracle plants a path struct, an object whose +0x9c holds a sentinel-filled
destination area and a node chain in guest memory, hooks the copy as a black
box that performs it and logs its three words. Each case diffs the ordered
log, EAX and ESP against an independent model and reads the destination area
back; the expected source address follows from the frame layout, so a wrong
block end is caught too. `--mutation-check` plants one defect at a time in
the model; every mutant must be caught by a fixed case. No MPQs are read.
"""
import argparse
import hashlib
import os
import random
import struct
from dataclasses import dataclass
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_ESP

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
ADDR = 0x67A9F0
COPY_F = 0x6829C0               # the block copy: three pushed words

M32 = 0xFFFFFFFF
POINT_LIMIT = 77                # the longest chain that is copied
TOP = emu.STACK + emu.STACK_SIZE - 0x1000   # machine.call places its words just below here
AREA_WORDS = POINT_LIMIT + 4    # the destination area: the longest copy and a few words past it
NODE_SIZE = 0x18                # x word at +8, y word at +0xa, next link at +0x14
POINT_MAX = 78                  # the loop guard stops at count >= 0x4e
SENTINEL = 0xABCD_ABCD          # fills the destination area before every run
# PUSH EBP; MOV EBP,ESP puts EBP four below the entry ESP (RET_MAGIC sits there):
# the first collected point lands at EBP-0x14.
FIRST_SLOT = TOP - 8 - 0x14


class CaseFailure(Exception):
    pass


def zigzag(nodes):
    """A chain whose every step differs: x grows on odd steps, y on even ones."""
    points = [(200, 300)]
    for index in range(1, nodes):
        previous_x, previous_y = points[-1]
        points.append((previous_x + 1, previous_y) if index % 2 else (previous_x, previous_y + 1))
    return tuple(points)


@dataclass
class Case:
    nodes: tuple                # (x, y) words in chain order; the last node ends it

    path: int = 0               # filled in by prepare()
    obj: int = 0
    dst: int = 0
    head: int = 0


def walk(case, mutation=None):
    """Model of the chain walk: (collected packed dwords)."""
    def word(value):
        if mutation == "the_coordinates_are_read_signed" and value >= 0x8000:
            return value - 0x10000
        return value

    previous = (0, 0) if mutation == "the_previous_step_starts_at_zero" else (-2, -2)
    collected = []
    kept = []
    current = 0
    while len(collected) < POINT_MAX:                 # the guard runs before each step
        if current + 1 >= len(case.nodes):
            break                                     # a null next ends the walk
        left, right = case.nodes[current], case.nodes[current + 1]
        dx = word(left[0]) - word(right[0])
        dy = word(left[1]) - word(right[1])
        if mutation == "the_first_step_is_always_kept":
            keep = True
        elif mutation == "the_step_compare_uses_only_x":
            keep = dx != previous[0]
        else:
            keep = (dx, dy) != previous
        if keep:
            kept.append(current)
            collected.append(right[0] | (right[1] << 16) if mutation == "the_saved_point_is_the_next_node"
                             else left[0] | (left[1] << 16))
            previous = (dx, dy)
        current += 1
    return tuple(collected), kept


def simulate(case, mutation=None):
    """Expected (ordered log, EAX, expected destination words)."""
    collected, kept = walk(case, mutation)
    count = len(collected)
    if mutation == "the_final_range_check_takes_seventy_eight":
        passes = 2 <= count <= POINT_MAX
    elif mutation == "the_low_end_of_the_range_is_wrong":
        passes = count >= 1
    else:
        passes = 2 <= count <= POINT_LIMIT
    log = []
    if passes and count:
        log.append(("copy", case.dst, FIRST_SLOT - 4 * (count - 1), 4 * count))
    words = tuple(reversed(collected)) if mutation != "the_copy_order_is_kept" else collected
    return tuple(log), count if passes else 0, (words if passes else ())


class Rig:
    """Hooks the block copy and performs it for real."""

    def __init__(self, machine):
        self.machine = machine
        self.log = []
        machine.hook(COPY_F, self.copy_block, 3)     # the guest pops its three pushes

    def copy_block(self, e):
        dst, src, length = e.arg(0), e.arg(1), e.arg(2)
        self.log.append(("copy", dst, src, length))
        block = bytes(e.mu.mem_read(src, length))
        e.mu.mem_write(dst, block)
        return dst


def prepare(machine, case):
    """Plant the destination area and the node chain; fill in the pointers."""
    obj = bytearray(0x9C + 4 * AREA_WORDS)
    for offset in range(0x9C, len(obj), 4):
        struct.pack_into("<I", obj, offset, SENTINEL)
    case.obj = machine.put(obj)
    case.dst = case.obj + 0x9C

    node_addrs = []
    for point in case.nodes:
        blob = bytearray(NODE_SIZE)
        struct.pack_into("<H", blob, 0x08, point[0] & 0xFFFF)
        struct.pack_into("<H", blob, 0x0A, point[1] & 0xFFFF)
        node_addrs.append(machine.put(blob))
    for index in range(len(node_addrs) - 1):
        machine.w32(node_addrs[index] + 0x14, node_addrs[index + 1])

    path = bytearray(0x40)
    struct.pack_into("<I", path, 0x30, case.obj)
    case.path = machine.put(path)
    case.head = node_addrs[0] if node_addrs else 0
    return case


def run_case(machine, rig, case, mutation=None):
    want_log, want_eax, want_words = simulate(case, mutation)

    machine.mu.mem_write(case.dst, struct.pack("<I", SENTINEL) * AREA_WORDS)
    rig.log.clear()

    eax = machine.call(ADDR, ecx=case.path, limit=100_000, regs={"eax": case.head},
                       require_return=True)

    if rig.log != list(want_log):
        raise CaseFailure(f"log differs:\n  got  {rig.log}\n  want {want_log}")
    if eax & M32 != want_eax:
        raise CaseFailure(f"EAX differs: got {eax:#x}, want {want_eax:#x}")
    esp = machine.mu.reg_read(UC_X86_REG_ESP)
    if esp != TOP:
        raise CaseFailure(f"stack after return: ESP = {esp:#x}, want {TOP:#x}")
    area = struct.unpack(f"<{AREA_WORDS}I", machine.read(case.dst, 4 * AREA_WORDS))
    expected_area = list(want_words) + [SENTINEL] * (AREA_WORDS - len(want_words))
    if list(area) != expected_area:
        raise CaseFailure(f"destination differs:\n  got  {area}\n  want {expected_area}")


MUTATIONS = [
    "the_step_compare_uses_only_x",
    "the_coordinates_are_read_signed",
    "the_previous_step_starts_at_zero",
    "the_first_step_is_always_kept",
    "the_final_range_check_takes_seventy_eight",
    "the_low_end_of_the_range_is_wrong",
    "the_copy_order_is_kept",
    "the_saved_point_is_the_next_node",
]


def fixed_cases():
    return [
        # The empty chain: EAX 0, nothing copied.
        Case(()),
        # One step kept once: the count is 1, so the answer is still 0.
        Case(((20, 30), (16, 30))),
        # A bend after the sentinel-swallowing first step (-2, -2): one point, no copy.
        Case(((10, 10), (12, 12), (13, 14))),
        # Two kept points: the copy runs root end first and the answer is 2.
        Case(((10, 10), (7, 12), (9, 9))),
        # Equal x steps with different y: both bends are kept.
        Case(((20, 30), (16, 31), (12, 25))),
        # A signed reading turns the second step into an equal one; the words do not.
        Case(((40000, 5), (0, 5), (25536, 5))),
        # A repeated tile: a zero first step is kept by the (-2, -2) sentinel.
        Case(((5, 5), (5, 5), (9, 9))),
        # 78 nodes collect 77 points: the longest copy.
        Case(zigzag(78)),
        # 79 nodes collect 78 points: past the range, so no copy and 0.
        Case(zigzag(79)),
        # 100 nodes stop at the 78-point guard: no copy and 0.
        Case(zigzag(100)),
    ]


def random_case(rng):
    length = rng.randrange(0, 12)
    return Case(tuple((rng.randrange(0, 300), rng.randrange(0, 300)) for _ in range(length)))


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=20261227)
    parser.add_argument("--count", type=int, default=300)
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
    rig = Rig(machine)

    specs = [prepare(machine, case) for case in fixed_cases()]
    rng = random.Random(args.seed)
    for _ in range(max(0, args.count - len(specs))):
        specs.append(prepare(machine, random_case(rng)))

    failures = 0
    for index, case in enumerate(specs):
        try:
            run_case(machine, rig, case)
        except (CaseFailure, RuntimeError) as error:
            failures += 1
            print(f"case {index} nodes={len(case.nodes)} head={case.head:#x}: FAIL: {error}")
    if failures:
        raise SystemExit(f"{failures} of {len(specs)} cases failed")
    print(f"ok: {len(specs)} cases for FUN_67A9F0 (path_corner_points)")

    if args.mutation_check:
        fixed_count = len(fixed_cases())
        uncaught = []
        for mutation in MUTATIONS:
            caught_at = None
            for index, case in enumerate(specs):
                try:
                    run_case(machine, rig, case, mutation=mutation)
                except (CaseFailure, RuntimeError):
                    caught_at = index
                    break
            if caught_at is None:
                uncaught.append(mutation)
                print(f"mutant {mutation}: NOT CAUGHT")
            elif caught_at >= fixed_count:
                uncaught.append(mutation)
                print(f"mutant {mutation}: only caught at case {caught_at}, not by a fixed case")
            else:
                print(f"caught {mutation} at case {caught_at}")
        if uncaught:
            raise SystemExit(f"uncaught mutants: {uncaught}")
        print(f"ok: {len(MUTATIONS)} mutations caught")


if __name__ == "__main__":
    main()