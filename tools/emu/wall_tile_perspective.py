# SPDX-License-Identifier: GPL-3.0-or-later
r"""Verify FUN_006b8950 (wall_tile_perspective) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python wall_tile_perspective.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 006b8950

FUN_006b8950 (0x6b8950..0x6b8de7) draws one wall tile's blocks through the
perspective pipeline. EAX is the mode word FUN_006b7fd0 keeps, and five stack
words follow (`ret 0x14`): the tile set, the x shift, the z shift, the light
table and the alpha byte.

`FUN_006b7fd0` fills the view rectangle at `[ebp-0x60]` from the screen words
`0x7c9138` and `0x7c913c` and writes the margin into `[ebp-0x20]`. A tile set
whose state word is past 9 raises 0x213 and one whose orientation word is past
4 raises 0x21b; both land on `FUN_00408090`, `FUN_00408a60` and the exit.

The tile loop reads the 12-byte wall entry of `orient + 6 * state` at
`0x74c100`, with the second pair at `+0x10`, shifts the x and z arguments left
13 in the caller's own stack slots and subtracts the tile's signed second word
from both z pairs. `FUN_006b9860` projects four points: the first pair twice
(once 0x20 further), then the second pair twice.

The four projected corners go through a cascade of four x87 blocks against the
rectangle. Each block asks the same four questions of its own corner, in the
order `left <= s`, `s < right`, `top <= t` and `t < bottom`, and hands the
corner to the next block at the first no. The first corner that answers yes to
all four is drawn; with none, the tile is skipped.

A drawn tile averages the two triples, blends the two light dwords byte by byte
into one packed colour, calls `FUN_006bba00` on the tile entry, then walks five
vertex slots at `0x971490` with a 0x60 stride. Slots 0 and 4 skip the two extra
projections, the others run them 8 slots further out. Each slot adds the margin
float to three floats and lights them through `FUN_006b9780`. The device word
at `0x970e78` then takes one indexed call with the eight words the code pushes,
and the frame's answer word becomes 1.

The oracle hooks the rectangle, the projection, the light, the tile block, the
assert pair and the device call. The rectangle, the projection and the light are
answered by a stand-in formula so the trace shows what FUN_006b8950 asks for.
The fixed cases cover both fatals, the empty tile set, each of the four cascade
blocks, the four rectangle bounds, the slot stride, the byte blend, the light
index, the result word and the tile step. The planted bugs drop each of those.
"""
import argparse
import hashlib
import os
import random
import struct
from pathlib import Path

import unicorn.x86_const

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"

ADDR = 0x6B8950
INIT_RECT = 0x6B7FD0
PROJECT = 0x6B9860
LIGHT_VERTEX = 0x6B9780
TILE_BLOCK = 0x6BBA00
ASSERT_MSG = 0x408090
FATAL = 0x408A60
EXIT_PROCESS = 0x681E09

WALL_TABLE = 0x74C100
WALL_DWORDS = 192
SCREEN_WIDTH = 0x7C9138
SCREEN_HEIGHT = 0x7C913C
DEVICE_OBJECT = 0x970E78
DEVICE_BUFFER = 0x74C0D0
DEVICE_INNER = 0x100
REGION_START = 0x971440
REGION_DWORDS = 152
VERTEX_BASE = 0x971490
VERTEX_END = 0x971670
VERTEX_STRIDE = 0x60
CORNER_FLOAT = 0x971450
SCRATCH_TWO = 0x9715D0
SCRATCH_THREE = 0x971610
SCRATCH_FOUR = 0x971490
TILE_STEP = 0x14
DEPTH_STEP = 0x20
STATE_LIMIT = 9
ORIENT_LIMIT = 4
LIGHT_STRIDE = 6
MARGIN_BIAS = 0x2F
SLOT_COUNT = 5
SLOT_OUTER = 8
LIGHT_WORDS = 3

STATE_FATAL = 0x213
ORIENT_FATAL = 0x21B
FATAL_TEXT = 0x6CC837

DRAW_PRIMITIVE = 5
DRAW_INDEX_COUNT = 0x1C4
DRAW_VERTEX_COUNT = 0xF
DRAW_TYPE = 0x16
DRAW_PRIORITY = 0x1C
DEVICE_VTABLE = 0x74

MUTATIONS = (
    "state_limit_wrong",
    "orient_shift_dropped",
    "table_stride_wrong",
    "second_corner_depth_dropped",
    "tile_word_dropped",
    "first_group_sign_flipped",
    "fourth_group_dropped",
    "top_bound_dropped",
    "bottom_bound_dropped",
    "left_right_test_dropped",
    "colour_bytes_swapped",
    "light_index_wrong",
    "vertex_stride_wrong",
    "margin_add_dropped",
    "draw_call_dropped",
    "result_store_dropped",
    "tile_step_wrong",
)


class Case:
    """One call: the mode, the tile set and the words the frame reads."""

    def __init__(self, **fields):
        self.mode = fields.get("mode", 2)
        self.states = fields.get("states", 0)
        self.count = fields.get("count", 1)
        self.tiles = fields.get("tiles", ((0, 0),))
        self.x_shift = fields.get("x_shift", 1)
        self.z_shift = fields.get("z_shift", 1)
        self.alpha = fields.get("alpha", 0xFF)
        self.lights = fields.get("lights", (0x10203040, 0x50607080))
        self.width = fields.get("width", 640)
        self.height = fields.get("height", 480)
        self.seed = fields.get("seed", 3)
        self.label = fields.get("label", "case")


class Stop(Exception):
    """FUN_00408a60 does not return: the run ends where the game ends it."""


def f32(value):
    """The single-precision value of an exact double."""
    return struct.unpack("<f", struct.pack("<f", value))[0]


def as_word(value):
    return value & 0xFFFFFFFF


def sign(value):
    return value - 0x100000000 if value >= 0x80000000 else value


def to_short(value):
    return sign(struct.unpack("<h", struct.pack("<H", value & 0xFFFF))[0])


def wall_dword(seed, index):
    """The wall table stand-in: a deterministic signed word per entry."""
    return ((seed * 40 + index * 977) % 1024) - 512


def region_dword(seed, index):
    """The vertex buffer's starting content, so a slot nobody wrote stays known."""
    return ((seed * 13 + index * 7919) % 2048) - 1024


def project(x, y, z):
    """The projection stand-in: the word for the callee's second argument and
    the one for its third. Both stay inside a small signed range."""
    return (x * 3 + y * 5 + z * 7) % 1024, (x * 7 - y * 3 + z * 11) % 1024 - 512


def blend(light_one, light_two):
    """The four byte averages FUN_006b8950 packs, in the order it packs them."""
    out = ((((light_two >> 0x18) & 0xFF) + ((light_one >> 0x18) & 0xFF)) >> 1) << 0x18
    out |= ((((light_two >> 0x10) & 0xFF) + ((light_one >> 0x10) & 0xFF)) >> 1) << 0x10
    out |= ((((light_one >> 8) & 0xFF) + ((light_two >> 8) & 0xFF)) >> 1) << 8
    out |= ((light_one & 0xFF) + (light_two & 0xFF)) >> 1
    return out


def rectangle(case):
    """What FUN_006b7fd0 leaves: the four rectangle words and the margin word,
    or None for the margin when the mode picks neither branch."""
    quotient = (case.width + (3 if case.width < 0 else 0)) >> 2
    rect = [0, 0, case.width, case.height - MARGIN_BIAS]
    margin = None
    if case.mode == 1:
        margin = -quotient
    elif case.mode == 2:
        margin = quotient
    if margin is not None:
        rect[2] -= quotient
        rect[0] += quotient
    return rect, margin


def clip(corners, rect, mutation):
    """The index of the first corner the cascade keeps, else None.

    Each block asks the same four questions of its own corner, in the order
    `left <= s`, `s < right`, `top <= t` and `t < bottom`. A corner that
    answers no is passed over for the next block; the last block ends the tile
    when it answers no.
    """
    left = f32(float(rect[0]))
    top = f32(float(rect[1]))
    right = f32(float(rect[2]))
    bottom = f32(float(rect[3]))
    flipped = mutation == "first_group_sign_flipped"
    groups = corners[:3] if mutation == "fourth_group_dropped" else corners

    for index, (s, t) in enumerate(groups):
        if index == 0 and flipped:
            if s >= left:
                continue
        elif s < left:
            continue
        if mutation != "left_right_test_dropped" and s >= right:
            continue
        if mutation != "top_bound_dropped" and t < top:
            continue
        if mutation != "bottom_bound_dropped" and t >= bottom:
            continue
        return index
    return None


def light_table(case):
    """The light table the callee walks: the case's words, padded to the five
    orientations plus the one past the end that the last orientation reads."""
    table = list(case.lights)
    while len(table) < ORIENT_LIMIT + 2:
        table.append(0)
    return table


def model(case, mutation, tiles_pointer, objects):
    """What FUN_006b8950 leaves behind for one case: the calls, the vertex
    buffer and the answer word."""
    calls = []
    mem = bytearray(b"".join(struct.pack("<i", region_dword(case.seed, index))
                             for index in range(REGION_DWORDS)))

    def offset(address):
        return address - REGION_START

    def store_f32(address, value):
        mem[offset(address):offset(address) + 4] = struct.pack("<f", value)

    def store_dword(address, value):
        mem[offset(address):offset(address) + 4] = struct.pack("<I", as_word(value))

    def load_f32(address):
        return struct.unpack("<f", mem[offset(address):offset(address) + 4])[0]

    def wall(byte_offset):
        return wall_dword(case.seed, (byte_offset - WALL_TABLE) // 4)

    x_shift = sign(as_word(case.x_shift << 0xD))
    z_shift = sign(as_word(case.z_shift << 0xD))
    rect, margin = rectangle(case)
    calls.append(("INIT", case.mode, rect[0], rect[1], rect[2], rect[3], margin))

    if as_word(case.states) > (STATE_LIMIT - 1 if mutation == "state_limit_wrong" else STATE_LIMIT):
        calls.append(("ASSERT", STATE_FATAL))
        calls.append(("FATAL", STATE_FATAL))
        return calls, bytes(mem), 0
    if case.count <= 0:
        return calls, bytes(mem), 0

    result = 0
    step = TILE_STEP + 4 if mutation == "tile_step_wrong" else TILE_STEP
    for tile_index in range(case.count):
        orient_word, tile_word = case.tiles[tile_index]
        orient = to_short(orient_word)
        tile_word = to_short(tile_word)
        orient = orient_word if mutation == "orient_shift_dropped" else orient >> 5
        if as_word(orient) > ORIENT_LIMIT:
            calls.append(("ASSERT", ORIENT_FATAL))
            calls.append(("FATAL", ORIENT_FATAL))
            return calls, bytes(mem), 0

        key = orient + LIGHT_STRIDE * case.states
        base = 12 * key + (4 if mutation == "table_stride_wrong" else 0)
        drop = 0 if mutation == "tile_word_dropped" else tile_word
        first_x = sign(wall(WALL_TABLE + base) + x_shift)
        first_y = sign(wall(WALL_TABLE + base + 4) + z_shift)
        first_z = sign(wall(WALL_TABLE + base + 8) - drop)
        second_x = sign(wall(WALL_TABLE + base + 0xC) + x_shift)
        second_y = sign(wall(WALL_TABLE + base + 0x10) + z_shift)
        second_z = sign(wall(WALL_TABLE + base + 0x14) - drop)

        corners = []
        for which in range(4):
            if which == 0:
                point = (first_x, first_y, first_z)
            elif which == 1:
                point = (first_x, first_y,
                         first_z if mutation == "second_corner_depth_dropped"
                         else sign(first_z - DEPTH_STEP))
            elif which == 2:
                point = (second_x, second_y, sign(second_z - DEPTH_STEP))
            else:
                point = (second_x, second_y, second_z)
            calls.append(("PROJ",) + point)
            first, second = project(*point)
            target = (CORNER_FLOAT, SCRATCH_TWO, SCRATCH_THREE, SCRATCH_FOUR)[which]
            store_f32(target, f32(float(first)))
            store_f32(target + 4, f32(float(second)))
            corners.append((load_f32(target), load_f32(target + 4)))

        if clip(corners, rect, mutation) is None:
            continue

        table = light_table(case)
        pick = orient + (1 if mutation == "light_index_wrong" else 0)
        light_one = table[orient]
        light_two = table[pick + 1]
        packed = blend(light_one, light_two)
        if mutation == "colour_bytes_swapped":
            top = (packed >> 0x18) & 0xFF
            packed = (packed & 0xFF00FF00) | top | ((packed & 0xFF) << 0x18)
        sum_x = sign((first_x + second_x) >> 1)
        sum_y = sign((first_y + second_y) >> 1)
        sum_z = sign((first_z + second_z) >> 1)
        calls.append(("TILE", tiles_pointer + tile_index * step, packed))

        margin_float = f32(float(margin)) if margin is not None else 0.0
        lights = (light_one, packed, light_two)
        vertex = VERTEX_BASE
        for slot in range(SLOT_COUNT):
            if slot != 0 and slot != 4:
                for which, point in enumerate((
                        (first_x, first_y, sign(first_z - SLOT_OUTER * slot)),
                        (second_x, second_y, sign(second_z - SLOT_OUTER * slot)))):
                    calls.append(("PROJ",) + point)
                    first, second = project(*point)
                    target = vertex - 0x40 + 0x40 * which
                    store_f32(target, f32(float(first)))
                    store_f32(target + 4, f32(float(second)))
            point = (sum_x, sum_y, sign(sum_z - SLOT_OUTER * slot))
            calls.append(("PROJ",) + point)
            first, second = project(*point)
            store_f32(vertex - 0x20, f32(float(first)))
            store_f32(vertex - 0x1C, f32(float(second)))
            for which in range(LIGHT_WORDS):
                target = vertex - 0x40 + 0x20 * which
                if mutation != "margin_add_dropped":
                    store_f32(target, f32(load_f32(target) + margin_float))
                light_word = lights[which]
                calls.append(("LIGHT", target, light_word, case.alpha))
                store_dword(target + 0x10, ((case.alpha & 0xFF) << 0x18) | (light_word & 0xFFFFFF))
            vertex += VERTEX_STRIDE - 4 if mutation == "vertex_stride_wrong" else VERTEX_STRIDE

        if mutation != "draw_call_dropped":
            calls.append(("DRAW", objects + DEVICE_INNER, objects, DRAW_PRIMITIVE,
                          DRAW_INDEX_COUNT, CORNER_FLOAT, DRAW_VERTEX_COUNT, DEVICE_BUFFER,
                          DRAW_TYPE, DRAW_PRIORITY))
        if mutation != "result_store_dropped":
            result = 1
    return calls, bytes(mem), result


class Rig:
    """Run FUN_006b8950 in the emulator with every callee hooked."""

    def __init__(self, machine):
        self.e = machine
        self.calls = []
        self.tiles_pointer = 0
        machine.hook(INIT_RECT, self.init_rect, 1)
        machine.hook(PROJECT, self.project, 3)
        machine.hook(LIGHT_VERTEX, self.light_vertex, 1)
        machine.hook(TILE_BLOCK, self.tile_block, 0)
        machine.hook(ASSERT_MSG, self.assert_msg, 0)
        machine.hook(FATAL, self.fatal, 0)
        machine.hook(EXIT_PROCESS, self.exit_process, 1)
        self.draw = self.slot("draw")
        self.objects = machine.alloc(0x400)
        machine.w32(self.objects, self.objects + 0x100)
        machine.w32(self.objects + 0x100 + DEVICE_VTABLE, self.draw)
        self.set = machine.alloc(0x80)
        self.tiles = machine.alloc(0x100)
        self.lights = machine.alloc(0x40)

    def slot(self, name):
        address = emu.STUB + 16 * (len(self.e.slots) + 1)
        self.e.slots[address] = (name, getattr(self, name))
        return address

    def reg(self, machine, name):
        return machine.mu.reg_read(getattr(unicorn.x86_const, "UC_X86_REG_" + name.upper()))

    # ---- the hooks ----------------------------------------------------
    def init_rect(self, machine):
        mode = self.reg(machine, "esi")
        rect, margin = rectangle(Case(width=sign(machine.r32(SCREEN_WIDTH)),
                                      height=sign(machine.r32(SCREEN_HEIGHT)), mode=mode))
        out = self.reg(machine, "ecx")
        for index, word in enumerate(rect):
            machine.w32(out + 4 * index, word)
        if margin is not None:
            machine.w32(self.reg(machine, "edi"), margin)
        self.calls.append(("INIT", mode, rect[0], rect[1], rect[2], rect[3], margin))
        return 0

    def project(self, machine):
        point = (sign(self.reg(machine, "ecx")), sign(self.reg(machine, "edx")), sign(machine.arg(0)))
        first, second = project(*point)
        machine.w32(machine.arg(1), first)
        machine.w32(machine.arg(2), second)
        self.calls.append(("PROJ",) + point)
        return 0

    def light_vertex(self, machine):
        target = self.reg(machine, "ecx")
        light_word = self.reg(machine, "edx")
        alpha = machine.arg(0)
        machine.w32(target + 0x10, ((alpha & 0xFF) << 0x18) | (light_word & 0xFFFFFF))
        self.calls.append(("LIGHT", target, light_word, alpha))
        return 0

    def tile_block(self, machine):
        self.calls.append(("TILE", self.reg(machine, "ecx"), self.reg(machine, "edx")))
        return 0

    def assert_msg(self, machine):
        self.calls.append(("ASSERT", machine.arg(0)))
        return 0x1234

    def fatal(self, machine):
        self.calls.append(("FATAL", machine.arg(2)))
        raise Stop()

    def exit_process(self, machine):
        self.calls.append(("EXIT", machine.arg(0)))
        raise Stop()

    def draw(self, machine):
        self.calls.append(("DRAW", self.reg(machine, "ecx"), machine.arg(0), machine.arg(1),
                           machine.arg(2), machine.arg(3), machine.arg(4), machine.arg(5),
                           machine.arg(6), machine.arg(7)))
        return 0, 8

    # ---- one call -----------------------------------------------------
    def run(self, case):
        machine = self.e
        self.calls = []
        self.tiles_pointer = self.tiles
        machine.w32(SCREEN_WIDTH, as_word(case.width))
        machine.w32(SCREEN_HEIGHT, as_word(case.height))
        for index in range(WALL_DWORDS):
            machine.w32(WALL_TABLE + 4 * index, wall_dword(case.seed, index))
        machine.mu.mem_write(REGION_START,
                             b"".join(struct.pack("<i", region_dword(case.seed, index))
                                      for index in range(REGION_DWORDS)))
        machine.w32(DEVICE_OBJECT, self.objects)
        machine.w32(self.set, as_word(case.states))
        machine.w32(self.set + 0x50, as_word(case.count))
        machine.w32(self.set + 0x54, self.tiles)
        for index, (orient_word, tile_word) in enumerate(case.tiles):
            machine.mu.mem_write(self.tiles + 20 * index,
                                 struct.pack("<HH", orient_word & 0xFFFF, tile_word & 0xFFFF))
        for index, light in enumerate(light_table(case)):
            machine.w32(self.lights + 4 * index, as_word(light))
        sp = emu.STACK + emu.STACK_SIZE - 0x1000 - 4 * 6
        machine.mu.mem_write(sp - 0x400, b"\0" * 0x400)
        try:
            value = machine.call(ADDR, self.set, case.x_shift, case.z_shift,
                                 self.lights, case.alpha, regs={"eax": case.mode})
        except Stop:
            value = 0
        return self.calls, machine.read(REGION_START, 4 * REGION_DWORDS), as_word(value)


def fixed_cases():
    """The cases that have to catch the planted bugs on their own."""
    return [
        Case(label="mode 2 with one tile"),
        Case(mode=1, label="mode 1 with a negative margin"),
        Case(mode=0, label="mode 0 leaves the margin word"),
        Case(states=10, label="the state word past the limit"),
        Case(count=0, label="an empty tile set"),
        Case(count=-1, label="a negative tile count"),
        Case(tiles=((0x100, 0),), label="an orientation past the limit"),
        Case(tiles=((0, -32),), label="a negative orientation"),
        Case(count=4, tiles=((0, 0), (0x20, 8), (0x40, -16), (0x60, 4)),
             label="four tiles through both groups"),
        Case(lights=(0x00FF0000, 0x0000FF00), label="a green light pair"),
        Case(lights=(0x11223344, 0x55667788), label="a full light pair"),
        Case(alpha=0x11, label="a low alpha"),
        Case(x_shift=0, z_shift=0, seed=1, label="no shift and a small table"),
        Case(width=320, height=240, label="a small screen"),
        Case(width=-640, height=480, label="a negative width"),
        Case(count=3, tiles=((0x80, 0x21), (0x20, 0), (0, 0x7F)), seed=9,
             label="three tiles with a wide table"),
        Case(states=9, count=2, tiles=((0, 0), (0x60, -1)), seed=5,
             label="the last state with two tiles"),
        Case(seed=0, x_shift=-3, z_shift=-3, tiles=((0, -100),),
             label="the first corner draws"),
        Case(seed=0, x_shift=-3, z_shift=-3, tiles=((0, -300),),
             label="the second corner draws"),
        Case(seed=0, x_shift=-3, z_shift=-3, tiles=((0x40, 300),),
             label="the third corner draws"),
        Case(seed=0, x_shift=-3, z_shift=-3, tiles=((0x60, -300),),
             label="the last corner draws"),
        Case(seed=0, x_shift=-3, z_shift=-3, count=2, tiles=((0, 0), (0, -100)),
             label="a skipped tile then a drawn one"),
        Case(seed=2, x_shift=-9, z_shift=-9, tiles=((160, -100),),
             label="a corner on the left bound"),
        Case(seed=39, x_shift=-9, z_shift=-9, tiles=((160, 100),),
             label="a corner on the right bound is passed over"),
        Case(seed=87, x_shift=-9, z_shift=-9, tiles=((160, -300),),
             label="a corner on the top bound"),
        Case(seed=14, x_shift=-9, z_shift=-9, tiles=((64, -300),),
             label="a corner on the bottom bound is passed over"),
    ]


def random_cases(rng, count):
    """Random modes, states, tiles and lights."""
    cases = []
    for _ in range(max(count, 0)):
        tiles = tuple((rng.choice((0, 0x20, 0x40, 0x60, 0x80)),
                       rng.choice((-300, -16, 0, 8, 300))) for _ in range(rng.randrange(1, 5)))
        cases.append(Case(
            mode=rng.choice((0, 1, 2, 3)),
            states=rng.randrange(0, 10),
            count=rng.randrange(0, len(tiles) + 1),
            tiles=tiles,
            x_shift=rng.randrange(-4, 5),
            z_shift=rng.randrange(-4, 5),
            alpha=rng.randrange(0, 0x100),
            lights=tuple(rng.randrange(0, 0x100000000) for _ in range(rng.randrange(2, 6))),
            width=rng.choice((320, 640, 800, -640)),
            height=rng.choice((240, 480, 600)),
            seed=rng.randrange(0, 16),
            label="random",
        ))
    return cases


def compare(number, case, got, want):
    if len(got) != len(want):
        raise SystemExit(f"FAIL case {number} {case.label!r}: field 0 length "
                         f"real {len(got)} != model {len(want)}")
    for index, (left, right) in enumerate(zip(got, want)):
        if left != right:
            raise SystemExit(f"FAIL case {number} {case.label!r}: field {index} "
                             f"real {left!r} != model {right!r}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--exe")
    parser.add_argument("--count", type=int, default=300)
    parser.add_argument("--seed", type=int, default=20261213)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()

    exe = args.exe
    if exe is None:
        env = os.environ.get("D2_GAME_EXE")
        exe = Path(env) if env else Path(emu.data_path()) / "bin" / "game.exe"
    exe = Path(exe)
    if hashlib.sha256(exe.read_bytes()).hexdigest() != GAME_SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")

    rig = Rig(emu.Emu(str(exe)))
    rng = random.Random(args.seed)
    fixed = fixed_cases()
    cases = fixed + random_cases(rng, args.count - len(fixed))

    def check(number, case, mutation):
        want = model(case, mutation, rig.tiles_pointer, rig.objects)
        compare(number, case, rig.run(case), want)

    for number, case in enumerate(cases):
        check(number, case, None)
    print(f"ok: {len(cases)} cases for FUN_{ADDR:08x} (wall_tile_perspective)")

    if args.mutation_check:
        caught = 0
        for mutation in MUTATIONS:
            bad = None
            for number, case in enumerate(cases):
                try:
                    check(number, case, mutation)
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