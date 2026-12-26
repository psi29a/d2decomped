# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_00647fb0 (the path record's outside-room flag) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python path_outside_room_flag.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 00647fb0

One fastcall argument, the path record in ECX, void, no callees: bit 0 of
[+0x34] is first cleared; a count at +0x28 of zero or less leaves it clear and
returns; otherwise every point — a pair of 16-bit words per slot from +0x9c —
is compared against the room's rectangle ([+0x1c]'s +0x4c / +0x50 origin and
+0x54 / +0x58 size, signed comparisons), and the flag is set as soon as the
room is null or one point lies outside it; all points inside leave it clear.
collision.md "Plumbing d2d does its own way" lists it among the path record's
flag readers and setters with no ported counterpart, and warp_walk_path.py
runs it only as a dependency sized so every window stays inside, claiming
nothing of the flag itself.

Mutants, each on the model side only: a count of zero expected to set the
flag; a null room expected to leave it clear; the rectangle's far edges
expected exclusive-of-inside rather than outside, its near edge inside rather
than outside; the y half expected never compared; the two 16-bit words
expected swapped. Each must fail some case.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"

ADDR = 0x647FB0
M32 = 0xFFFFFFFF


def _u32(value):
    return value & M32


def expect(case, zero_sets=False, null_clears=False, far_strict=False, near_excl=False,
           ignore_y=False, swap=False):
    """The [+0x34] value the model expects; each flag is one mutant's bend."""
    base = case["pattern"] & ~1
    if case["count"] <= 0:
        return base | 1 if zero_sets else base
    if case["room"] == 0:
        return base if null_clears else base | 1
    left, top, width, height = case["rect"]

    def axis_out(value, start, size):
        low = (value <= start) if near_excl else (value < start)
        high = (value > start + size) if far_strict else (value >= start + size)
        return low or high

    for i in range(case["count"]):
        slot = case["words"][i] if i < len(case["words"]) else 0
        px, py = slot & 0xFFFF, (slot >> 16) & 0xFFFF
        if swap:
            px, py = py, px
        if axis_out(px, left, width) or (not ignore_y and axis_out(py, top, height)):
            return base | 1
    return base


def mutated(name, case):
    """A bent expect; each bend must diverge somewhere."""
    bends = {"count_zero_sets_flag": {"zero_sets": True},
             "null_room_leaves_clear": {"null_clears": True},
             "far_edge_strict": {"far_strict": True},
             "near_edge_exclusive": {"near_excl": True},
             "y_ignored": {"ignore_y": True},
             "words_swapped": {"swap": True}}
    return expect(case, **bends[name])


MUTATIONS = ("count_zero_sets_flag", "null_room_leaves_clear", "far_edge_strict",
             "near_edge_exclusive", "y_ignored", "words_swapped")

REC = 0x2A100000                      # the path record this test scripts itself in main()
ROOM = 0x2A101000                     # the room block, and its rectangle


def make_case(rng):
    """A scripted world: a pattern for +0x34, a count, a room (or null) with a rectangle,
    and word slots biased to the rectangle's edges."""
    left = rng.choice((0, 5, -7, 10))
    top = rng.choice((0, 8, 30))
    width = rng.choice((0x10000, 3, 16, 20, -4))
    height = rng.choice((0x10000, 2, 12, 10, -3))
    room = 0 if rng.random() < 0.3 else ROOM
    count = rng.choice((0, 1, 2, -1, 3, rng.randrange(0, 5)))
    edges = [left, left + width, left - 1, left + 1]
    y_edges = [top, top + height, top - 1, top + 1]

    def word():
        return rng.choice(edges + y_edges + [rng.getrandbits(16)])

    words = []
    for _ in range(max(count, 0) if count > 0 else 0):
        words.append(word() | (word() << 16))
    return {"pattern": rng.choice((0xFFFFFFFE, 0xFFFFFFFF, 0xFFFFFFF6, rng.getrandbits(32))),
            "count": count, "room": room, "rect": (left, top, width, height),
            "words": words}


def scenario(machine, case):
    """Write the record's fields; count and pattern include their signed boundaries."""
    machine.w32(REC + 0x34, case["pattern"])
    machine.w32(REC + 0x28, case["count"] & M32)
    machine.w32(REC + 0x1C, case["room"])
    for i, word in enumerate(case["words"]):
        machine.w32(REC + 0x9C + 4 * i, word)
    if case["room"]:
        machine.w32(ROOM + 0x4C, case["rect"][0])
        machine.w32(ROOM + 0x50, case["rect"][1])
        machine.w32(ROOM + 0x54, case["rect"][2])
        machine.w32(ROOM + 0x58, case["rect"][3])


FIXED_CASES = [
    {"pattern": 0xFFFFFFFF, "count": 2, "room": ROOM, "rect": (10, 10, 20, 16),
     "words": [(15 | 15 << 16), (30 - 1 | 26 - 1 << 16)]},        # every point inside: the flag clears
    {"pattern": 0xFFFFFFFF, "count": 0, "room": ROOM, "rect": (10, 10, 20, 16), "words": []},
    {"pattern": 0xFFFFFFFE, "count": 1, "room": 0, "rect": (0, 0, 0, 0),
     "words": [(5 | 5 << 16)]},                                    # a null room sets it
    {"pattern": 0xFFFFFFFE, "count": 1, "room": ROOM, "rect": (10, 10, 20, 16),
     "words": [(30 | 15 << 16)]},                                  # the far x edge: outside
    {"pattern": 0xFFFFFFFE, "count": 1, "room": ROOM, "rect": (10, 10, 20, 16),
     "words": [(10 | 10 << 16)]},                                  # both near edges: inside
    {"pattern": 0xFFFFFFFF, "count": 1, "room": ROOM, "rect": (0, 10, 40000, 2),
     "words": [(30000 | 11 << 16)]},                               # inside both ways: swapping x and y sets it
    {"pattern": 0xFFFFFFFE, "count": 1, "room": ROOM, "rect": (0, 10, 40000, 2),
     "words": [(5 | 99 << 16)]},                                   # only y outside: ignoring y clears it
]


def verify(machine, case):
    """Run the real function and diff [+0x34] against the model; returns problems."""
    entry_stack = emu.STACK + emu.STACK_SIZE - 0x1000
    scenario(machine, case)
    machine.call(ADDR, regs={"ECX": REC}, limit=5_000)
    got = machine.r32(REC + 0x34)
    problems = []
    if machine.mu.reg_read(emu.UC_X86_REG_EIP) != emu.RET_MAGIC:
        problems.append("did not return to the stub")
    if (machine.mu.reg_read(emu.UC_X86_REG_ESP) & M32) != entry_stack:
        problems.append("stack not back at its entry through a plain RET")
    want = expect(case) if case["claim"] is None else mutated(case["claim"], case)
    if got != want:
        problems.append(f"[+0x34] {got:#x}, the model says {want:#x}")
    return problems


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=20261225)
    parser.add_argument("--count", type=int, default=40)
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
    machine.mu.mem_write(REC, b"\x00" * 0x100)               # the scripted record and room block
    machine.mu.mem_write(ROOM, b"\x00" * 0x60)
    rng = random.Random(args.seed)
    cases = []
    for fixed in FIXED_CASES:
        case = dict(fixed)
        case["claim"] = None
        cases.append(case)
    while len(cases) < args.count:
        case = make_case(rng)
        case["claim"] = None
        cases.append(case)

    for index, case in enumerate(cases):
        problems = verify(machine, case)
        if problems:
            raise SystemExit(f"case {index}: " + "; ".join(problems))
    print(f"ok: {len(cases)} cases for FUN_{ADDR:08x} path_outside_room_flag")

    if args.mutation_check:
        for claim in MUTATIONS:
            caught = None
            for index, case in enumerate(cases):
                case["claim"] = claim
                problems = verify(machine, case)
                case["claim"] = None
                if problems:
                    caught = (index, problems[0])
                    break
            if caught is None:
                raise SystemExit(f"FAIL {claim} not caught")
            print(f"caught FUN_{ADDR:08x}.{claim} — case {caught[0]}: {caught[1]}")
        print("mutants ok")


if __name__ == "__main__":
    main()