# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_0064db70 (grid_clear_point_bits) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python grid_clear_point_bits.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 0064db70

FUN_0064db70 clears one bits mask out of the one subtile's collision-grid word. Its inputs arrive
in registers and one stack dword (ret 0x4): ECX the room record, EBX the x, EAX the bits mask, and
the stack dword the y. The body pushes that y and moves x into EDX for the point lookup
FUN_00463740(room, x, y), then reads the grid with room_collision_grid_get (FUN_0061a010) of the
cell record. From the grid fields at +0, +4 and +8 the index is

    ((y - [g+4]) * [g+8] - [g+0] + x)      (32-bit wrap)

and the low word of ~EAX is ANDed into word `index` of the 16-bit array at [g+0x20]. No bounds
check runs: a negative index writes below the array. A zero from the point lookup or from the
grid read stops the function with EAX 0; a null array base stops it too, leaving EAX holding the
grid record; the write path leaves EAX on the word address. This is the clear twin of
grid_set_point_bits (FUN_0064ddb0, the OR side); the register convention comes from the shape-1
arm of grid_clear_shape_bits (FUN_0064eba0, call at 0x64ebc4) and from the two calls in the
pattern clear FUN_0064ec10 (collision.md "The stamp family").

Both lookups are hooked, so this test supplies the values. The array sits between two observable
margins, so a wrapped index shows up too. Observations are the returned EAX, the whole block after
the call, the ordered hook log with each argument, and EBX/ESI/EDI after the return (the function
keeps ESI and EDI through its pushes and only reads EBX). Fixed cases walk a plain clear, a mask
whose high word must stay out of memory, the three stopping paths, a null room record and a
negative index; each planted defect diverges on at least one of them.
"""
import argparse
import hashlib
import os
import random
import struct
from pathlib import Path

from unicorn.x86_const import (
    UC_X86_REG_EBX,
    UC_X86_REG_ECX,
    UC_X86_REG_EDX,
    UC_X86_REG_EDI,
    UC_X86_REG_EIP,
    UC_X86_REG_ESI,
)

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
ADDR = 0x64DB70
POINT_LOOKUP = 0x463740       # FUN_00463740(ECX room, EDX x, y on the stack): the cell record
GRID_GET = 0x61A010           # room_collision_grid_get(ECX cell): the grid record, +0x20 its array
WORDS = 256                   # grid cells, each a 16-bit word
MARGIN = 4096                 # observable bytes on both sides of the array, for a wrapped index
MASK32 = 0xFFFFFFFF
LIMIT = 200
EBX_KEEP = 0xEB3EB3EB
ESI_KEEP = 0xE51E51E5
EDI_KEEP = 0xED1ED1ED


class CaseFailure(Exception):
    pass


def wrap32(value):
    return value & MASK32


def signed32(value):
    """The wrapped value read as a signed dword, so a negative index lands below the array."""
    value = wrap32(value)
    return value - 0x1_0000_0000 if value >= 0x8000_0000 else value


def words_with(preset):
    """An empty word array with a few cells filled in, by index."""
    words = [0] * WORDS
    for index, value in preset.items():
        words[index] = value
    return words


class Rig:
    """Runs one scripted case against the two hooked callees."""

    def __init__(self, machine):
        self.machine = machine
        self.case = None
        self.log = []
        machine.hook(POINT_LOOKUP, self.on_lookup, 1)
        machine.hook(GRID_GET, self.on_grid, 0)

    def on_lookup(self, e):
        # The real callee's own guard: a null room record returns 0.
        room = e.mu.reg_read(UC_X86_REG_ECX) & 0xFFFFFFFF
        x = e.mu.reg_read(UC_X86_REG_EDX) & 0xFFFFFFFF
        y = e.arg(0) & 0xFFFFFFFF
        self.log.append(("point", room, x, y))
        if room == 0:
            return 0
        return self.case["cell"] or 0

    def on_grid(self, e):
        self.log.append(("grid", e.mu.reg_read(UC_X86_REG_ECX) & 0xFFFFFFFF))
        return self.case["grid"] or 0


def build(machine, spec):
    """Script the fake cell, grid and word array; return the case with concrete addresses."""
    words = list(spec["words"])
    assert len(words) == WORDS
    block = machine.alloc(2 * WORDS + 2 * MARGIN)
    span = block + MARGIN
    initial = bytearray(b"\0" * (2 * WORDS + 2 * MARGIN))
    for i, word in enumerate(words):
        machine.mu.mem_write(span + 2 * i, struct.pack("<H", word & 0xFFFF))
        initial[MARGIN + 2 * i:MARGIN + 2 * i + 2] = struct.pack("<H", word & 0xFFFF)
    cell = None if spec.get("no_cell") else machine.alloc(8)
    grid = None if spec.get("no_grid") else machine.alloc(0x24)
    base = 0 if spec.get("no_base") else span
    if grid is not None:
        machine.w32(grid + 0, wrap32(spec["g0"]))
        machine.w32(grid + 4, wrap32(spec["g4"]))
        machine.w32(grid + 8, wrap32(spec["g8"]))
        machine.w32(grid + 0x20, base)
    if cell is None or spec["room"] == 0:
        stop = "cell"          # the point lookup's own null-room guard answers 0
    elif grid is None:
        stop = "grid"
    elif base == 0:
        stop = "base"
    else:
        stop = None
    return {"room": spec["room"] & 0xFFFFFFFF, "x": spec["x"], "y": spec["y"], "mask": spec["mask"],
            "g0": spec["g0"], "g4": spec["g4"], "g8": spec["g8"], "words": words,
            "cell": cell, "grid": grid, "base": base, "span": span, "block": block,
            "initial": bytes(initial), "stop": stop}


def stock_index(case):
    return signed32((case["y"] - case["g4"]) * case["g8"] - case["g0"] + case["x"])


def predict(case, mutation):
    """What a model of this function produces for one case; `mutation` bends the logic and must
    diverge on some fixed case."""
    index = stock_index(case)
    scale = 2
    width = 2
    mask = case["mask"] & 0xFFFF
    clear_mask = (~mask) & 0xFFFF
    op = "and"
    stop = case["stop"]
    writes = stop is None
    if mutation == "xy_roles_swapped":
        index = signed32((case["x"] - case["g4"]) * case["g8"] - case["g0"] + case["y"])
    elif mutation == "cell_origin_y_ignored":
        index = signed32(case["y"] * case["g8"] - case["g0"] + case["x"])
    elif mutation == "cell_origin_x_ignored":
        index = signed32((case["y"] - case["g4"]) * case["g8"] + case["x"])
    elif mutation == "stride_ignored":
        index = signed32((case["y"] - case["g4"]) - case["g0"] + case["x"])
    elif mutation == "cell_scale_ignored":
        scale = 1
    elif mutation == "bits_not_inverted":
        clear_mask = mask
    elif mutation == "bits_or_instead_of_and":
        op = "or"
    elif mutation == "cell_guard_dropped" and stop == "cell":
        stop = None
        writes = True

    log = [("point", case["room"], case["x"] & 0xFFFFFFFF, case["y"] & 0xFFFFFFFF)]
    if mutation == "args_x_y_swapped":
        log[0] = ("point", case["room"], case["y"] & 0xFFFFFFFF, case["x"] & 0xFFFFFFFF)
    if stop != "cell":
        log.append(("grid", case["cell"] or 0))

    image = bytearray(case["initial"])
    if writes and case["base"]:
        at = MARGIN + index * scale
        if at >= 0 and at + width <= len(image):
            old = int.from_bytes(image[at:at + width], "little")
            value = (old | clear_mask) if op == "or" else (old & clear_mask)
            image[at:at + width] = (value & ((1 << (8 * width)) - 1)).to_bytes(width, "little")

    if stop == "cell" or stop == "grid":
        eax = 0
    elif stop == "base":
        eax = 0 if mutation == "eax_zero_on_base_null" else case["grid"]
    elif writes:
        eax = wrap32(case["base"] + index * scale)
    else:
        eax = 0
    return (eax, bytes(image), log)


def check(rig, case, mutation=None):
    want = predict(case, mutation)
    machine = rig.machine
    rig.case = case
    rig.log = []
    eax = machine.call(ADDR, case["y"], ecx=case["room"], limit=LIMIT,
                       regs={"eax": case["mask"], "ebx": case["x"] & 0xFFFFFFFF,
                             "esi": ESI_KEEP, "edi": EDI_KEEP})
    got = (eax & 0xFFFFFFFF, machine.read(case["block"], len(case["initial"])), list(rig.log))
    diffs = []
    if machine.mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
        diffs.append(f"the run did not return to its caller (eip {machine.mu.reg_read(UC_X86_REG_EIP):08x})")
    if got[0] != want[0]:
        diffs.append(f"eax: got {got[0]:#010x}, model says {want[0]:#010x}")
    if got[1] != want[1]:
        at = next((i for i in range(len(want[1])) if want[1][i] != got[1][i]), 0)
        diffs.append(f"block: first differing byte {at}, got {got[1][at:at + 2].hex()} want {want[1][at:at + 2].hex()}")
    if got[2] != want[2]:
        diffs.append(f"calls: got {got[2]}, model says {want[2]}")
    for register, keep in ((UC_X86_REG_EBX, case["x"] & 0xFFFFFFFF),
                           (UC_X86_REG_ESI, ESI_KEEP), (UC_X86_REG_EDI, EDI_KEEP)):
        after = machine.mu.reg_read(register) & 0xFFFFFFFF
        if after != keep:
            diffs.append(f"register {register:#x}: got {after:#010x}, expected {keep:#010x} kept")
    if diffs:
        raise CaseFailure(f"{mutation or 'model'}: " + "; ".join(diffs))


# Fixed scenarios: a plain clear, a mask with a high word, the three stopping paths, a null room
# record and a negative index.
FIXED_CASES = [
    {"room": 0x1000, "x": 3, "y": 5, "mask": 0x0040, "g0": 2, "g4": 1, "g8": 16},
    {"room": 0x1000, "x": 3, "y": 5, "mask": 0x8001_0040, "g0": 2, "g4": 1, "g8": 16,
     "words": words_with({65: 0x0001, 66: 0x0002})},
    {"room": 0x1000, "x": 3, "y": 5, "mask": 0x0040, "g0": 2, "g4": 1, "g8": 16, "no_cell": True},
    {"room": 0x1000, "x": 3, "y": 5, "mask": 0x0040, "g0": 2, "g4": 1, "g8": 16, "no_grid": True},
    {"room": 0x1000, "x": 3, "y": 5, "mask": 0x0040, "g0": 2, "g4": 1, "g8": 16, "no_base": True},
    {"room": 0, "x": 3, "y": 5, "mask": 0x0040, "g0": 2, "g4": 1, "g8": 16},
    {"room": 0x1000, "x": 0, "y": 0, "mask": 0x0100, "g0": 8, "g4": 0, "g8": 16},
]

# Model defects; each must diverge from the real code on at least one fixed case.
MUTATIONS = [
    ("xy_roles_swapped", "the row uses x and the column uses y"),
    ("cell_origin_y_ignored", "the -[g+4] origin term is dropped"),
    ("cell_origin_x_ignored", "the -[g+0] origin term is dropped"),
    ("stride_ignored", "the *[g+8] stride is dropped"),
    ("cell_scale_ignored", "the word address skips the *2 scaling"),
    ("bits_not_inverted", "the mask reaches the AND without the NOT"),
    ("bits_or_instead_of_and", "the mask is ORed in instead of ANDed out"),
    ("args_x_y_swapped", "the point lookup gets y in EDX and x on the stack"),
    ("cell_guard_dropped", "a null cell record still fetches a grid and writes"),
    ("eax_zero_on_base_null", "the null array base path answers 0"),
]


def random_case(rng):
    words = [0] * WORDS
    for i in rng.sample(range(WORDS), 6):
        words[i] = rng.randrange(0, 0x1_0000)
    spec = {"room": rng.choice((0, 0x1000, 0x2000)),
            "x": rng.randrange(-8, 40),
            "y": rng.randrange(-8, 40),
            "mask": rng.randrange(0, 0x1_0000_0000),
            "g0": rng.randrange(-16, 16),
            "g4": rng.randrange(-16, 16),
            "g8": rng.choice((1, 8, 16, 32)),
            "words": words}
    roll = rng.random()
    if roll < 0.1:
        spec["no_cell"] = True
    elif roll < 0.18:
        spec["no_grid"] = True
    elif roll < 0.26:
        spec["no_base"] = True
    return spec


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--count", type=int, default=60)
    parser.add_argument("--seed", type=int, default=20261217)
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
    machine.alloc(1 << 20)          # slack below the case blocks, for a wrapped index
    rng = random.Random(args.seed)
    cases = [dict(spec) for spec in FIXED_CASES]
    for spec in cases:
        spec.setdefault("words", [0] * WORDS)
    while len(cases) < args.count:
        cases.append(random_case(rng))

    rig = Rig(machine)
    for case_index, spec in enumerate(cases):
        case = build(machine, spec)
        try:
            check(rig, case)
        except CaseFailure as e:
            raise SystemExit(f"case {case_index}: FAIL: {e}") from None
    print(f"{len(cases)} cases ok")

    if not args.mutation_check:
        return

    uncaught = []
    for name, _ in MUTATIONS:
        caught_at = None
        for case_index, spec in enumerate(FIXED_CASES):
            fresh = dict(spec)
            fresh.setdefault("words", [0] * WORDS)
            case = build(machine, fresh)
            try:
                check(rig, case, mutation=name)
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
