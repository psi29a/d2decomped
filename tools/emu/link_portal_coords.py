# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_00553590 (link_portal_coords) in game.exe 1.14d.

Run: cd tools/emu && .venv/bin/python link_portal_coords.py --exe /path/to/game.exe --mutation-check

# gaps-runs: FUN_00553590

`FUN_00553590` (0x553590..0x5536db) is fastcall with ECX the unit and EDX the
second unit, no stack arguments and a plain RET via MOV ESP,EBP. A null unit
raises the internal error at line 0x753 (unit) or 0x755 (unit2): the line is
the third stack word at 0x408a60, and 0x408090 runs for real.

    v_x(u2) = type2 in 2,4,5 ? [path2 + 0xc]            # the static path, no null check
             : path2 ? GetXPos(path2) : 0               # FUN_006488c0, nstack 1
    v_y(u2) = type2 in 2,4,5 ? [path2 + 0x10]
             : path2 ? GetYPos(path2) : 0               # FUN_00648900, nstack 1
    [ [unit + 0x14] + 0x20 ] = v_x(u2)                  # the unit's data block
    [ [unit + 0x14] + 0x24 ] = v_y(u2)
    v_x(u), v_y(u) with the roles swapped go to [ [unit2 + 0x14] + 0x20/+0x24 ]

    room2 = unit_room(unit2)                            # FUN_00620bb0, nstack 1
    if room2:
        FUN_00619730(room2, buf)                       # the room rect, nstack 2
        [ [unit + 0x14] + 0x18 ] = buf + 0x10
        [ [unit + 0x14] + 0x1c ] = buf + 0x14
    room = unit_room(unit)
    if room:
        FUN_00619730(room, buf)
        [ [unit2 + 0x14] + 0x18 ] = buf + 0x10
        [ [unit2 + 0x14] + 0x1c ] = buf + 0x14

The type gate is the position idiom collision.md documents: types 2, 4 and 5
read the static path (+0xc x, +0x10 y), any other type reads the dynamic path
through GetXPos/GetYPos, or 0 when the path is null. The rect hook writes the
two dwords the caller reads (rect+0x10, rect+0x14); the real getter copies
eight dwords from room+0x4c or zero-fills for a null room. EAX at return is
the first rect dword when the unit's room is non-null, else 0 (the last
unit_room answer).

The rig carves the units, data blocks, paths and rooms out of one allocation,
so the model predicts each logged pointer; the data blocks and paths take a
sentinel fill (0x0C0FFEE0) and the observables read back the four data dwords
at +0x18..+0x27 of each unit's block, the 0x100-byte unit images, the
ordered hook log, the result (ret + EAX, or halt + line), EAX and ESP.

`--mutation-check` plants one defect per run in the model; a mutant must be
caught by a fixed case.
"""
import argparse
import hashlib
import os
import random
import struct
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_EAX, UC_X86_REG_EIP, UC_X86_REG_ESP

FUNC = 0x553590
NAME = "link_portal_coords"
SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
M32 = 0xFFFFFFFF
FATAL_REPORT = 0x408A60          # the line is its third stack word
PATH_GET_X = 0x6488C0            # GetXPos, one stack word
PATH_GET_Y = 0x648900            # GetYPos, one stack word
UNIT_ROOM = 0x620BB0             # unit_room, one stack word
ROOM_RECT = 0x619730             # the room rect, two stack words
STATIC_TYPES = (2, 4, 5)
LINE_UNIT = 0x753
LINE_UNIT2 = 0x755
SENTINEL = 0x0C0FFEE0
LIMIT = 4000
KEYS = ("result", "log", "d1", "d2", "u1", "u2", "eax", "esp")

# The block layout: one allocation, fixed slots, so the model can name them.
U1, U2, D1, D2 = 0, 0x100, 0x200, 0x280
P1, P2, R1, R2 = 0x300, 0x340, 0x400, 0x480
UNIT_SIZE = 0x100


class Halt(Exception):
    """game.exe took the fatal-error path; args[0] is the source line."""


def fill(machine, base, size):
    machine.mu.mem_write(base, struct.pack("<I", SENTINEL) * (size // 4))


def unit_image(case, which, base):
    """The seeded bytes of one unit block, for the rig to write and the
    model to compare against."""
    buf = bytearray(struct.pack("<I", SENTINEL) * (UNIT_SIZE // 4))
    unit_type = case[0] if which == 1 else case[1]
    data = base + (D1 if which == 1 else D2)
    path_null = case[2] if which == 1 else case[3]
    path = 0 if path_null else base + (P1 if which == 1 else P2)
    struct.pack_into("<I", buf, 0x00, unit_type)
    struct.pack_into("<I", buf, 0x14, data)
    struct.pack_into("<I", buf, 0x2c, path)
    return bytes(buf)


def parse(case, mutation, base):
    """The model: the log, the four data dwords per unit, EAX and the result."""
    (type1, type2, p1null, p2null, sx1, sy1, sx2, sy2, px, py,
     r1null, r2null, rect10, rect14, unull, u2null,
     px2, py2, rect10b, rect14b) = case
    log = []
    d1 = [SENTINEL] * 4                      # +0x18, +0x1c, +0x20, +0x24
    d2 = [SENTINEL] * 4
    images = (unit_image(case, 1, base), unit_image(case, 2, base))
    halt = None
    if unull:
        halt = LINE_UNIT
    elif u2null and mutation != "second_null_check_dropped":
        halt = 0x754 if mutation == "halt_line_unit2_wrong" else LINE_UNIT2
    if halt is not None:
        return {"result": ("halt", halt), "log": (), "d1": tuple(d1),
                "d2": tuple(d2), "u1": images[0], "u2": images[1],
                "eax": None, "esp": None}
    static = {2, 5} if mutation == "static_set_drops_four" else STATIC_TYPES
    if mutation == "static_set_drops_five":
        static = {2, 4}

    def coords(unit_type, path_null, sx, sy, path):
        """One unit's x and y, with the log entries the read produces."""
        if unit_type in static:
            vx = SENTINEL if mutation == "static_x_offset_wrong" else sx
            vy = sx if mutation == "static_y_offset_wrong" else sy
            return vx, vy
        if path_null and mutation != "dynamic_null_guard_dropped":
            return 0, 0
        log.append(("path_x", 0 if path_null else path))
        log.append(("path_y", 0 if path_null else path))
        if mutation == "path_x_answer_ignored":
            vx = 0 if path_null else path
        elif path_null:
            vx = 0
        elif path == base + P1:
            vx = px
        else:
            vx = px2
        if path_null:
            vy = py
        elif path == base + P1:
            vy = py
        else:
            vy = py2
        return vx & M32, vy & M32

    # Blocks A/B: unit2's x and y into the unit's data at +0x20/+0x24.
    gate_type = type1 if mutation == "gate_on_wrong_unit" else type2
    vx2, vy2 = coords(gate_type, p2null, sx2, sy2, base + P2)
    # Blocks C/D: the unit's x and y into unit2's data at +0x20/+0x24.
    ux1, uy1 = coords(type1, p1null, sx1, sy1, base + P1)
    if mutation == "xy_swapped":
        vx2, vy2 = vy2, vx2
        ux1, uy1 = uy1, ux1
    if mutation != "data_block_offset_wrong":
        if mutation != "own_data_instead_of_other":
            d1[2], d1[3] = vx2, vy2
            d2[2], d2[3] = ux1, uy1
        else:
            d1[2], d1[3] = ux1, uy1

    # Block E: unit2's room rect into the unit's data at +0x18/+0x1c.
    e_unit = base + (U1 if mutation == "rect_room_swapped" else U2)
    e_null = r1null if mutation == "rect_room_swapped" else r2null
    e_room = 0 if e_null else base + (R1 if mutation == "rect_room_swapped" else R2)
    log.append(("unit_room", e_unit))
    went_e = e_room != 0
    if went_e and mutation != "rect_write_dropped":
        log.append(("rect", e_room))
        e10, e14 = ((rect10, rect14) if e_room == base + R1
                    else (rect10b, rect14b))
        d1[0] = e10 & M32
        d1[1] = (e10 if mutation == "rect_second_dword_wrong" else e14) & M32

    # Block F: the unit's room rect into unit2's data at +0x18/+0x1c.
    went_f = False
    if mutation != "unit_room_call_dropped":
        log.append(("unit_room", base + U1))
        went_f = not r1null
        if went_f and mutation != "rect_write_dropped":
            log.append(("rect", base + R1))
            d2[0] = rect10 & M32
            d2[1] = (rect10 if mutation == "rect_second_dword_wrong"
                     else rect14) & M32
    eax = (rect10 & M32) if (went_f and mutation != "eax_zeroed") else 0
    return {"result": ("ret", eax), "log": tuple(log), "d1": tuple(d1),
            "d2": tuple(d2), "u1": images[0], "u2": images[1],
            "eax": eax, "esp": None}


class Rig:
    """The emulated game with the fatal path and the five callees hooked."""

    def __init__(self, exe, seed):
        self.machine = emu.Emu(exe)
        self.rng = random.Random(seed)
        self.events = []
        self.answers = {}
        machine = self.machine
        base = machine.alloc(0x1000)
        self.base = base
        self.sp_init = emu.STACK + emu.STACK_SIZE - 0x1000
        machine.hook(FATAL_REPORT, self.fatal, 0)
        machine.hook(PATH_GET_X, self.on_path_x, 1)
        machine.hook(PATH_GET_Y, self.on_path_y, 1)
        machine.hook(UNIT_ROOM, self.on_unit_room, 1)
        machine.hook(ROOM_RECT, self.on_room_rect, 2)
        self.blocks = {"u1": base + U1, "u2": base + U2, "d1": base + D1,
                       "d2": base + D2, "p1": base + P1, "p2": base + P2,
                       "r1": base + R1, "r2": base + R2}

    def fatal(self, machine):
        raise Halt(machine.arg(2))

    def on_path_x(self, machine):
        path = machine.arg(0)
        self.events.append(("path_x", path))
        return self.answers["px"].get(path, self.answers["px_fallback"])

    def on_path_y(self, machine):
        path = machine.arg(0)
        self.events.append(("path_y", path))
        return self.answers["py"].get(path, self.answers["py_fallback"])

    def on_unit_room(self, machine):
        unit = machine.arg(0)
        self.events.append(("unit_room", unit))
        return self.answers["room"][unit]

    def on_room_rect(self, machine):
        room = machine.arg(0)
        buf = machine.arg(1)
        self.events.append(("rect", room))
        r10, r14 = self.answers["rect"].get(room, self.answers["rect_fallback"])
        machine.w32(buf + 0x10, r10)
        machine.w32(buf + 0x14, r14)
        return 0

    def run(self, case):
        (type1, type2, p1null, p2null, sx1, sy1, sx2, sy2, px, py,
         r1null, r2null, rect10, rect14, unull, u2null,
         px2, py2, rect10b, rect14b) = case
        machine = self.machine
        mu = machine.mu
        self.events = []
        p1, p2 = self.blocks["p1"], self.blocks["p2"]
        r1, r2 = self.blocks["r1"], self.blocks["r2"]
        self.answers = {
            "px": {p1: px & M32, p2: px2 & M32}, "px_fallback": px & M32,
            "py": {p1: py & M32, p2: py2 & M32}, "py_fallback": py & M32,
            "room": {self.blocks["u1"]: 0 if r1null else r1,
                     self.blocks["u2"]: 0 if r2null else r2},
            "rect": {r1: (rect10 & M32, rect14 & M32),
                     r2: (rect10b & M32, rect14b & M32)},
            "rect_fallback": (rect10 & M32, rect14 & M32)}
        for name, size in (("u1", UNIT_SIZE), ("u2", UNIT_SIZE), ("d1", 0x80),
                           ("d2", 0x80), ("p1", 0x40), ("p2", 0x40),
                           ("r1", 0x80), ("r2", 0x80)):
            fill(machine, self.blocks[name], size)
        machine.w32(self.blocks["p1"] + 0x0c, sx1 & M32)
        machine.w32(self.blocks["p1"] + 0x10, sy1 & M32)
        machine.w32(self.blocks["p2"] + 0x0c, sx2 & M32)
        machine.w32(self.blocks["p2"] + 0x10, sy2 & M32)
        mu.mem_write(self.blocks["u1"], unit_image(case, 1, self.base))
        mu.mem_write(self.blocks["u2"], unit_image(case, 2, self.base))
        try:
            machine.call(FUNC, ecx=0 if unull else self.blocks["u1"],
                         edx=0 if u2null else self.blocks["u2"], limit=LIMIT)
            eax = mu.reg_read(UC_X86_REG_EAX)
            result = ("ret", eax)
        except Halt as halt:
            eax = None
            result = ("halt", halt.args[0])
        return {"result": result, "log": tuple(self.events),
                "d1": tuple(machine.r32(self.blocks["d1"] + off)
                            for off in (0x18, 0x1c, 0x20, 0x24)),
                "d2": tuple(machine.r32(self.blocks["d2"] + off)
                            for off in (0x18, 0x1c, 0x20, 0x24)),
                "u1": bytes(mu.mem_read(self.blocks["u1"], UNIT_SIZE)),
                "u2": bytes(mu.mem_read(self.blocks["u2"], UNIT_SIZE)),
                "eax": eax,
                "esp": None if eax is None else mu.reg_read(UC_X86_REG_ESP),
                "eip": mu.reg_read(UC_X86_REG_EIP)}


def case(type1=0, type2=0, p1null=False, p2null=False, sx1=0x2468, sy1=0x1357,
         sx2=0x5FFE, sy2=0x7E12, px=0x0000ABCD, py=0x0000EF01, r1null=False,
         r2null=False, rect10=0x0A0B0C0D, rect14=0x70717273, unull=False,
         u2null=False, px2=0x11112222, py2=0x33334444,
         rect10b=0x1A1B1C1D, rect14b=0x60616263):
    if type1 in STATIC_TYPES:
        p1null = False
    if type2 in STATIC_TYPES:
        p2null = False
    return (type1, type2, p1null, p2null, sx1, sy1, sx2, sy2, px, py,
            r1null, r2null, rect10, rect14, unull, u2null,
            px2, py2, rect10b, rect14b)


def fixed_cases():
    """(the case tuple): both null halts, the static and dynamic reads with
    their null paths, the room-rect blocks with one or both rooms null, the
    mixed type pairs and the type set's edges."""
    return [
        case(),                                   # both dynamic, both rooms set
        case(unull=True),                         # the null unit halts at 0x753
        case(u2null=True),                        # the null unit2 halts at 0x755
        case(type1=2, r1null=True),               # static unit, dynamic unit2, room only for unit2
        case(type1=5, type2=4, r1null=True, r2null=True),   # both static, no rooms
        case(type1=4, type2=4),                   # the static set's middle member on both
        case(type1=0, type2=1, p1null=True),      # the unit's path null
        case(p1null=True, p2null=True, r1null=True, r2null=True),   # both paths null
        case(type2=5, r1null=True),               # static unit2, room only for the unit
        case(type1=7, type2=3),                   # types past the set stay dynamic
        case(type1=2, type2=2),                   # both static, both rooms set
        case(type1=1, type2=6),                   # dynamic pairs past the set
        case(type1=3, type2=2, p2null=False),     # dynamic unit, static unit2
        case(type1=5, type2=5, r1null=True, r2null=True),   # static pair, no rooms
        case(rect10=0x1234, rect14=0x1234),       # both rect dwords equal
        case(type1=2, type2=6, r2null=True),      # static unit with the unit's room null
        case(px=0x11223344, py=0x55667788, px2=0x99AABBCC, py2=0xDDEEFF00,
             rect10=0x01020304, rect14=0x05060708,
             rect10b=0x11121314, rect14b=0x15161718),  # distinct answers per path and room
    ]


MUTATIONS = (
    "static_set_drops_four", "static_set_drops_five", "gate_on_wrong_unit",
    "static_x_offset_wrong", "static_y_offset_wrong",
    "dynamic_null_guard_dropped", "path_x_answer_ignored", "xy_swapped",
    "data_block_offset_wrong", "own_data_instead_of_other",
    "rect_room_swapped", "rect_write_dropped", "rect_second_dword_wrong",
    "halt_line_unit2_wrong", "second_null_check_dropped", "eax_zeroed",
    "unit_room_call_dropped",
)


def random_case(rng):
    """Random types, paths, rooms and rect values; a static-type unit keeps a path, since the static read has no null check."""
    type1 = rng.choice([0, 1, 2, 3, 4, 5, 6, 7])
    type2 = rng.choice([0, 1, 2, 3, 4, 5, 6, 7])
    p1null = False if type1 in STATIC_TYPES else rng.randrange(2) == 0
    p2null = False if type2 in STATIC_TYPES else rng.randrange(2) == 0
    sx1 = rng.getrandbits(32)
    sy1 = rng.getrandbits(32)
    sx2 = rng.getrandbits(32)
    sy2 = rng.getrandbits(32)
    rect10 = rng.getrandbits(32) or 1
    rect14 = rng.getrandbits(32) or 1
    rect10b = rng.getrandbits(32) or 1
    rect14b = rng.getrandbits(32) or 1
    return case(type1=type1, type2=type2, p1null=p1null, p2null=p2null,
                sx1=sx1, sy1=sy1, sx2=sx2, sy2=sy2,
                px=rng.getrandbits(32), py=rng.getrandbits(32),
                px2=rng.getrandbits(32), py2=rng.getrandbits(32),
                r1null=rng.randrange(2) == 0, r2null=rng.randrange(2) == 0,
                rect10=rect10, rect14=rect14, rect10b=rect10b, rect14b=rect14b,
                unull=rng.randrange(24) == 0, u2null=rng.randrange(24) == 0)


def describe(key, got, want):
    """A short line naming the first difference of one observable."""
    if key == "log":
        for index in range(max(len(got), len(want))):
            left = got[index] if index < len(got) else None
            right = want[index] if index < len(want) else None
            if left != right:
                return f"step {index}: got={left!r} want={right!r}"
        return f"{len(got)} steps against {len(want)}"
    if key in ("u1", "u2"):
        for index in range(len(want)):
            if got[index] != want[index]:
                return (f"first difference at +0x{index:x}: got=0x{got[index]:02x} "
                        f"want=0x{want[index]:02x}")
        return f"length got={len(got)} want={len(want)}"
    if isinstance(got, int) and isinstance(want, int):
        return f"got=0x{got:08x} want=0x{want:08x}"
    return f"got={got!r} want={want!r}"


def check(rig, seed, count, mutation=None):
    """Run the fixed cases then random ones; return a message on the first
    difference between the run and the model."""
    rng = random.Random(seed)
    rig.rng.seed(seed)
    cases = fixed_cases()
    while len(cases) < count:
        cases.append(random_case(rng))
    for number, spec in enumerate(cases):
        got = rig.run(spec)
        want = parse(spec, mutation, rig.base)
        if got["result"][0] == "ret":
            want["esp"] = rig.sp_init
        for key in KEYS:
            if want[key] is not None and got[key] != want[key]:
                return (f"case {number} FUN_{FUNC:08x} inputs={spec!r} {key}: "
                        f"{describe(key, got[key], want[key])}")
        if got["result"][0] == "ret" and got["eip"] != emu.RET_MAGIC:
            return (f"case {number} FUN_{FUNC:08x} did not return: "
                    f"eip={got['eip']:08x}")
    return None


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--count", type=int, default=200)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count < 1:
        raise SystemExit("--count must be at least 1")
    exe = args.exe
    if exe is None:
        env = os.environ.get("D2_GAME_EXE")
        exe = Path(env) if env else Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")
    rig = Rig(str(exe), args.seed)
    difference = check(rig, args.seed, args.count)
    if difference:
        raise SystemExit(f"FAIL {difference}")
    print(f"ok: {max(args.count, len(fixed_cases()))} cases for FUN_{FUNC:08x} ({NAME})")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(rig, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught FUN_{FUNC:08x}.{mutation}: {caught[:140]}")
        print(f"ok: {len(MUTATIONS)} mutations caught for FUN_{FUNC:08x}")


if __name__ == "__main__":
    main()