# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_0064da40 (grid_clear_plus_bits) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python grid_clear_plus_bits.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 0064da40

FUN_0064da40 clears one bits mask out of the plus-shaped set of five subtiles around one point, in
the room's collision grid. Its inputs arrive in registers and on the stack (ret 0x8): ECX the room
record, EBX the x, EDI the y, the first stack dword the bits mask and the second stack dword the
same room record again, which the body reloads into ECX before each lookup. The five subtiles are
(x-1, y), (x, y), (x+1, y), (x, y-1) and (x, y+1) — the four arms plus the centre.

For each of the five the body repeats one chain. `FUN_00463740` (the point lookup: room in ECX, x in
EDX, y on the stack) picks the cell record; `FUN_0061a010` (room_collision_grid_get) reads that
cell's grid record; the fields at +0, +4 and +8 give

    index = ((y - [g+4]) * [g+8] - [g+0] + x)      (32-bit wrap)

and the low word of ~bits is ANDed into word `index` of the 16-bit array at [g+0x20]. The three
guards of the chain — a zero from the point lookup, a zero from the grid read and a null array base
— are tested per arm and jump past that arm only, so one missing cell skips one subtile and the run
carries on with the next. Nothing is returned: EAX on the way out is whatever the last arm's chain
left there.

The register convention comes from the shape-2 arm of grid_clear_shape_bits (FUN_0064eba0, call at
0x64ebd9) and from the five calls in the pattern clear FUN_0064ec10 (0x64ec3f, 0x64ec83, 0x64ec9a,
0x64ecda, 0x64ecf1), which is also where the plus shows up: patterns 1 and 3 clear the box first and
then call this with 0x1000 / 0x2000, and pattern 5 is the plus alone. This is the clear twin of
grid_set_plus_bits (FUN_0064dc80, the OR side); collision.md "The stamp family" names it as the
shape-2 clear.

Both callees are hooked, so this test supplies their answers. Each arm gets its own cell record, its
own grid record and its own word array, all between observable margins, so a wrapped index and a
wrong arm both show up. The point hook answers a lookup from the cell of the coordinate it was given
and the grid hook answers from that cell, so a wrong coordinate reaches the wrong grid and the write
lands in the wrong block; the log records the (room, x, y) each lookup got. Observations are that
ordered log, the five blocks after the call, and EBX/EDI/ESI after the return (the function pushes
ESI and EDI and only writes ESI). Fixed cases walk a plain clear, a mask whose high word must stay
out of memory, one arm missing at a time, a null room record, a row stride of 64 with an origin
offset, and a negative index; each planted defect diverges on at least one of them.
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
ADDR = 0x64DA40
POINT_LOOKUP = 0x463740       # FUN_00463740(ECX room, EDX x, y on the stack): the cell record
GRID_GET = 0x61A010           # room_collision_grid_get(ECX cell): the grid record, +0x20 its array
WORDS = 256                   # grid cells per arm, each a 16-bit word
MARGIN = 4096                 # observable bytes on both sides of an array, for a wrapped index
SPAN = 2 * WORDS + 2 * MARGIN
MASK32 = 0xFFFFFFFF
LIMIT = 600
ESI_KEEP = 0xE51E51E5

# The five subtiles the body walks, in the order it walks them: x-1, x, x+1, y-1, y+1.
ARMS = (("x-1", -1, 0), ("x", 0, 0), ("x+1", 1, 0), ("y-1", 0, -1), ("y+1", 0, 1))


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
    """Runs one scripted case against the two hooked callees.

    Each arm has its own cell record, so the log doubles as a map of which cell each lookup got.
    The grid hook answers from that cell, so a wrong coordinate shows up in the log.
    """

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
        # The real callee answers with the cell of that coordinate; the hook does the same, so a
        # wrong coordinate reaches the wrong grid and the write lands in the wrong block.
        found = self.case["by_xy"].get((x, y))
        return (found["cell"] or 0) if found else 0

    def on_grid(self, e):
        cell = e.mu.reg_read(UC_X86_REG_ECX) & 0xFFFFFFFF
        for arm in self.case["cells"]:
            if arm["cell"] == cell:
                self.log.append(("grid", cell))
                return arm["grid"] or 0
        return 0


def build(machine, spec):
    """Script the five fake cells, grids and word arrays; return the case with concrete addresses."""
    cells = []
    for arm_index, (_name, _dx, _dy) in enumerate(ARMS):
        arm_spec = spec["arms"][arm_index]
        words = list(arm_spec["words"])
        assert len(words) == WORDS
        block = machine.alloc(SPAN)
        span = block + MARGIN
        initial = bytearray(b"\0" * SPAN)
        for i, word in enumerate(words):
            machine.mu.mem_write(span + 2 * i, struct.pack("<H", word & 0xFFFF))
            initial[MARGIN + 2 * i:MARGIN + 2 * i + 2] = struct.pack("<H", word & 0xFFFF)
        cell = None if arm_spec.get("no_cell") else machine.alloc(8)
        grid = None if arm_spec.get("no_grid") else machine.alloc(0x24)
        base = 0 if arm_spec.get("no_base") else span
        if grid is not None:
            machine.w32(grid + 0, wrap32(arm_spec["g0"]))
            machine.w32(grid + 4, wrap32(arm_spec["g4"]))
            machine.w32(grid + 8, wrap32(arm_spec["g8"]))
            machine.w32(grid + 0x20, base)
        cells.append({"cell": cell, "grid": grid, "base": base, "block": block,
                      "initial": bytes(initial)})

    room = spec["room"] & 0xFFFFFFFF
    room_arg = spec.get("room_arg", room)
    by_xy = {}
    for arm_index, (_name, dx, dy) in enumerate(ARMS):
        key = ((spec["x"] + dx) & 0xFFFFFFFF, (spec["y"] + dy) & 0xFFFFFFFF)
        by_xy.setdefault(key, cells[arm_index])
    return {"room": room, "room_arg": room_arg, "x": spec["x"] & 0xFFFFFFFF,
            "y": spec["y"] & 0xFFFFFFFF,
            "mask": spec["mask"], "arms": [dict(a) for a in spec["arms"]], "cells": cells,
            "by_xy": by_xy}


def arm(g0=2, g4=1, g8=16, preset=None, **flags):
    return {"g0": g0, "g4": g4, "g8": g8, "words": words_with(preset or {}), **flags}


def spec(arms=None, room=0x1000, x=3, y=5, mask=0x0040):
    return {"room": room, "x": x, "y": y, "mask": mask,
            "arms": [dict(a) for a in (arms if arms is not None else [arm() for _ in ARMS])]}


def predict(case, mutation, arms=ARMS):
    """What a model of this function produces for one case; `mutation` bends the logic and must
    diverge on some fixed case. `arms` leaves out an arm index for the dropped-arm defects.
    Returns (blocks image, ordered hook log)."""
    clear_mask = (~case["mask"]) & 0xFFFF
    op = "and"
    log = []
    image = bytearray()
    for cell in case["cells"]:
        image += cell["initial"]
    for arm_index, (_name, dx, dy) in enumerate(arms):
        arm_spec = case["arms"][arm_index]
        cell = case["cells"][arm_index]
        ax = case["x"] + dx
        ay = case["y"] + dy
        if mutation == "arm_dx_dy_swapped" and (dx or dy):
            ax, ay = case["x"] + dy, case["y"] + dx

        # The room reaches the callee in ECX from the second stack dword; a caller that pushes a
        # different value there is caught by this field.
        log.append(("point", case["room_arg"], ax & 0xFFFFFFFF, ay & 0xFFFFFFFF))
        if case["room_arg"] == 0:
            continue                        # the point lookup's own null-room guard answers 0
        # The hook answers a lookup from the cell of that coordinate and only then reads a grid,
        # so an arm with no cell record produces no grid line at all.
        found = case["by_xy"].get((ax & 0xFFFFFFFF, ay & 0xFFFFFFFF))
        if found is not None and found["cell"] is not None:
            log.append(("grid", found["cell"]))
        if cell["cell"] is None or cell["grid"] is None or cell["base"] == 0:
            continue

        index = signed32((ay - arm_spec["g4"]) * arm_spec["g8"] - arm_spec["g0"] + ax)
        scale = 2
        if mutation == "xy_roles_swapped":
            index = signed32((ax - arm_spec["g4"]) * arm_spec["g8"] - arm_spec["g0"] + ay)
        elif mutation == "cell_origin_y_ignored":
            index = signed32(ay * arm_spec["g8"] - arm_spec["g0"] + ax)
        elif mutation == "cell_origin_x_ignored":
            index = signed32((ay - arm_spec["g4"]) * arm_spec["g8"] + ax)
        elif mutation == "stride_ignored":
            index = signed32((ay - arm_spec["g4"]) - arm_spec["g0"] + ax)
        elif mutation == "cell_scale_ignored":
            scale = 1
        elif mutation == "bits_not_inverted":
            clear_mask = case["mask"] & 0xFFFF
        elif mutation == "bits_or_instead_of_and":
            op = "or"

        at = MARGIN + index * scale
        if at < 0 or at + 2 > SPAN:
            continue
        start = arm_index * SPAN + at
        old = int.from_bytes(image[start:start + 2], "little")
        value = (old | clear_mask) if op == "or" else (old & clear_mask)
        image[start:start + 2] = (value & 0xFFFF).to_bytes(2, "little")

    return (bytes(image), log)


# The dropped-arm defects: the arm is left out of the walk entirely, so neither its lookup nor its
# write happens.
ARMS_DROPPED = {"centre_arm_skipped": (1,), "last_arm_skipped": (4,)}


def check(rig, case, mutation=None):
    machine = rig.machine
    rig.case = case
    rig.log = []
    dropped = ARMS_DROPPED.get(mutation)
    arms = tuple(a for i, a in enumerate(ARMS) if i not in (dropped or ())) if dropped else ARMS
    want_image, want_log = predict(case, mutation, arms=arms)

    # ret 0x8 reads [ebp+8] then [ebp+0xc]; emu.call pushes its arguments upwards, so the last
    # argument it is given is the one the body reads first.
    machine.call(ADDR, case["room_arg"], case["mask"], ecx=case["room"], limit=LIMIT,
                 regs={"ebx": case["x"] & 0xFFFFFFFF, "edi": case["y"] & 0xFFFFFFFF,
                       "esi": ESI_KEEP})

    diffs = []
    if machine.mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
        diffs.append(f"the run did not return to its caller (eip {machine.mu.reg_read(UC_X86_REG_EIP):08x})")

    got_image = b"".join(machine.read(cell["block"], SPAN) for cell in case["cells"])
    if got_image != want_image:
        at = next((i for i in range(len(want_image)) if want_image[i] != got_image[i]), 0)
        diffs.append(f"blocks: first differing byte {at}, got {got_image[at:at + 2].hex()} "
                     f"want {want_image[at:at + 2].hex()}")

    if list(rig.log) != want_log:
        diffs.append(f"calls: got {list(rig.log)}, model says {want_log}")

    for register, keep in ((UC_X86_REG_EBX, case["x"] & 0xFFFFFFFF),
                           (UC_X86_REG_EDI, case["y"] & 0xFFFFFFFF),
                           (UC_X86_REG_ESI, ESI_KEEP)):
        after = machine.mu.reg_read(register) & 0xFFFFFFFF
        if after != keep:
            diffs.append(f"register {register:#x}: got {after:#010x}, expected {keep:#010x} kept")

    if diffs:
        raise CaseFailure(f"{mutation or 'model'}: " + "; ".join(diffs))


# Fixed scenarios: a plain clear, a mask with a high word, one arm missing at a time, a null room
# record and a negative index.
FIXED_CASES = [
    spec(),
    spec(mask=0x8001_0040, arms=[arm(preset={i: 0x0001}) for i in range(WORDS)]),
    spec(arms=[arm(no_cell=True)] + [arm() for _ in ARMS[1:]]),
    spec(arms=[arm(), arm(no_grid=True)] + [arm() for _ in ARMS[2:]]),
    spec(arms=[arm(), arm(), arm(no_base=True)] + [arm() for _ in ARMS[3:]]),
    spec(arms=[arm() for _ in ARMS[:3]] + [arm(no_cell=True), arm()]),
    spec(room=0),
    # A row stride of 64 with an origin offset, so the row and the column land on indices that
    # differ by 64 and each cell holds a different value.
    spec(x=2, y=7, mask=0x0040,
         arms=[arm(g0=3, g4=5, g8=64, preset={i: (i * 7 + 1) & 0xFFFF for i in range(WORDS)})
               for _ in ARMS]),
    # A large origin so the index goes negative and the write lands below the array, in the margin.
    spec(x=3, y=5, mask=0x0040, arms=[arm(g0=4000, g4=1, g8=16) for _ in ARMS]),
    spec(x=0, y=0, mask=0x0100, arms=[arm(g0=8, g4=0) for _ in ARMS]),
]

# Model defects; each must diverge from the real code on at least one fixed case.
MUTATIONS = [
    ("centre_arm_skipped", "the (x, y) arm is dropped"),
    ("last_arm_skipped", "the (x, y+1) arm is dropped"),
    ("arm_dx_dy_swapped", "an arm's offsets go into the other axis"),
    ("xy_roles_swapped", "the row uses x and the column uses y"),
    ("cell_origin_y_ignored", "the -[g+4] origin term is dropped"),
    ("cell_origin_x_ignored", "the -[g+0] origin term is dropped"),
    ("stride_ignored", "the *[g+8] stride is dropped"),
    ("cell_scale_ignored", "the word address skips the *2 scaling"),
    ("bits_not_inverted", "the mask reaches the AND without the NOT"),
    ("bits_or_instead_of_and", "the mask is ORed in instead of ANDed out"),
]


def random_case(rng):
    arms = []
    for _ in ARMS:
        arm_spec = arm(g0=rng.randrange(-16, 16), g4=rng.randrange(-16, 16),
                       g8=rng.choice((1, 8, 16, 32)),
                       preset={i: rng.randrange(0, 0x1_0000) for i in rng.sample(range(WORDS), 4)})
        roll = rng.random()
        if roll < 0.08:
            arm_spec["no_cell"] = True
        elif roll < 0.14:
            arm_spec["no_grid"] = True
        elif roll < 0.2:
            arm_spec["no_base"] = True
        arms.append(arm_spec)
    return spec(arms=arms, room=rng.choice((0, 0x1000, 0x2000)),
                x=rng.randrange(-8, 40), y=rng.randrange(-8, 40),
                mask=rng.randrange(0, 0x1_0000_0000))


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--count", type=int, default=60)
    parser.add_argument("--seed", type=int, default=20261228)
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

    total = max(args.count, len(FIXED_CASES))     # the hand cases run whatever --count asks for
    machine = emu.Emu(str(exe))
    machine.alloc(1 << 20)          # slack below the case blocks, for a wrapped index
    rng = random.Random(args.seed)
    cases = [dict(s) for s in FIXED_CASES]
    while len(cases) < total:
        cases.append(random_case(rng))

    rig = Rig(machine)
    for case_index, s in enumerate(cases[:total]):
        try:
            check(rig, build(machine, s))
        except CaseFailure as e:
            raise SystemExit(f"case {case_index}: FAIL: {e}") from None
    print(f"ok: {total} cases for FUN_0064da40 grid_clear_plus_bits")

    if not args.mutation_check:
        return

    for name, _ in MUTATIONS:
        caught_at = None
        for case_index, s in enumerate(FIXED_CASES):
            try:
                check(rig, build(machine, dict(s)), mutation=name)
            except CaseFailure:
                caught_at = case_index
                break
        if caught_at is None:
            raise SystemExit(f"mutant {name} was not caught")
        print(f"caught FUN_0064da40.{name}")
    print("mutants ok")


if __name__ == "__main__":
    main()