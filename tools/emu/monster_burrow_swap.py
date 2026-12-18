# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_004afce0 (monster_burrow_swap) in game.exe 1.14d.

Run: cd tools/emu && .venv/bin/python monster_burrow_swap.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_004afce0

`FUN_004afce0` (0x4afce0..0x4aff58) is the burrow and emerge hook collision.md
describes at :3246 (batch 20): message 0xc dives, messages 0xa and 0xe surface
and any other message returns. Its two call sites are `004b0213` and
`004b0347`, both in `FUN_004aff60`.

    EAX the message type, ESI the unit, plain RET (POP EDI)
    004afce0  EAX 0xc -> the dive; otherwise 0xe or 0xa -> the surface,
              anything else to the epilogue
    004afece  the dive: the unit's flags word at +0xc4 loses bits 0xe
              (AND 0xfffffff1); the surface sets them (OR 0xe). A null unit
              skips that word
    004afcf5  the cell, once per grid pair so twice per branch: types 2, 4
              and 5 read the static path at [unit+0x2c] (+0x10 the y, +0xc
              the x) with no null check, the other types go through
              FUN_00648900 / FUN_006488c0 (0 when there is no path)
    004afd4b  FUN_00620bb0(unit) gives the room, then FUN_0064cbe0(room, x, y,
              0x1000) for the dive and FUN_0064cb90 for the surface, then the
              same pair with 0x100
    004afdc7  FUN_00649190(unit, 5) for the dive, (unit, 1) for the surface;
              FUN_00648ce0(path, 0) for the dive, (path, 0x3c01) for the
              surface
    004afdda  FUN_004da0f0(unit): a zero answer runs the dive's particle
              block, a nonzero one runs the surface's and the dive returns
    particle  the dive allocates with FUN_004da000(unit) first, then both
              branches stop the fade with FUN_004da690(unit) and set
              FUN_004da6e0(unit, 1) for the dive, (unit, 0) for the surface,
              FUN_004da200(unit, 0, 0, 2, 1) / (0, 0, -8, 1) the offset and
              FUN_004da2a0(unit, 0, 0, 0xa0, 0) / (0, 0, 0, 0) the bounds
    004aff57  POP EDI, RET

The stack-argument counts come from the callees' own epilogues: `ret 4` for
`FUN_00620bb0` and the two path getters, `ret 0x10` for the two grid helpers
(names.tsv: room, x, y and the flag word), `ret 8` for `FUN_00649190` (the
width into the path's +0x48) and `FUN_00648ce0` (the pattern into +0x50),
`ret 4` for `FUN_004da000`, `FUN_004da0f0` and `FUN_004da690` and `ret 0x14`
for `FUN_004da200` and `FUN_004da2a0`; `FUN_004da6e0` is fastcall and pops
nothing. The y read comes before the x read in both branches, and the four
pushes in front of `FUN_00620bb0` stay on the stack for the grid call, which
is what makes its `ret 0x10` balance.

The rig builds a fake unit, path, room and particle. Record handles are not
involved: the log carries the unit, the path and the room pointers the body
passed, the flags word it pushed and the x and y it read, so the type dispatch
and the two grid pairs show directly. The observables are the ordered calls and
the unit's flags word; the rig raises when the body leaves ESP or EIP elsewhere.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu
from unicorn.x86_const import (UC_X86_REG_ECX, UC_X86_REG_EDX, UC_X86_REG_EIP,
                               UC_X86_REG_ESP)

FUNC = 0x4AFCE0
NAME = "monster_burrow_swap"
SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
MSG_DIVE = 0xC
MSG_SURFACE_A = 0xA
MSG_SURFACE_E = 0xE
UNIT_TYPE = 0x0              # the word that picks the cell read
UNIT_PATH = 0x2C             # the unit's path object
UNIT_FLAGS = 0xC4            # the flags word the body edits
PATH_X = 0xC                 # the static path's x
PATH_Y = 0x10                # the static path's y
STATIC_TYPES = (2, 4, 5)     # the types that read the static path
FLAG_CLEAR = 0xFFFFFFF1      # AND ~0xe on the dive
FLAG_SET = 0xE               # OR 0xe on the surface
GRID_BIG = 0x1000
GRID_SMALL = 0x100
WIDTH_DIVE = 5
WIDTH_SURFACE = 1
PATTERN_DIVE = 0
PATTERN_SURFACE = 0x3C01
VEL_DIVE = (0, 0, 2, 1)
VEL_SURFACE = (0, 0, 0xFFFFFFF8, 1)
BOUNDS_DIVE = (0, 0, 0xA0, 0)
BOUNDS_SURFACE = (0, 0, 0, 0)

ROOM_AT = 0x620BB0           # FUN_00620bb0(unit), one stack word
GRID_AND = 0x64CBE0          # clears the flag word, four stack words
GRID_OR = 0x64CB90           # sets the flag word, four stack words
PATH_WIDTH = 0x649190        # (unit, width), two stack words
PATH_PATTERN = 0x648CE0      # (path, pattern), two stack words
PATH_GET_X = 0x6488C0        # the word at path + 2
PATH_GET_Y = 0x648900        # the word at path + 6
MOTION_DRAW = 0x4DA0F0       # the particle the unit already has
MOTION_NEW = 0x4DA000        # allocates one
MOTION_DONE = 0x4DA690       # stops the fade
MOTION_FLAG = 0x4DA6E0       # fastcall: ECX the unit, EDX the flag
MOTION_VEL = 0x4DA200        # five stack words
MOTION_BOUNDS = 0x4DA2A0     # five stack words
LIMIT = 400000
KEYS = ("calls", "flags")


def parse(case, mutation, rig):
    """The model: the same path game.exe takes, its calls and its flags."""
    msg, unit_type, has_path, flags, x, y, sx, sy, particle = case
    calls = []
    word = flags
    path = rig.path if has_path else 0
    static = unit_type in STATIC_TYPES
    if mutation == "static_types_wrong":
        static = unit_type in (2, 5)

    def read_y():
        if static:
            return sy
        if path == 0:
            return 0
        if mutation == "gety_skipped":
            return 0
        calls.append(("gety", (path, y)))
        return y

    def read_x():
        if static:
            if mutation == "static_pair_swapped":
                return sy
            return sx
        if path == 0:
            return 0
        if mutation == "getx_skipped":
            return 0
        calls.append(("getx", (path, x)))
        return x

    dive = msg == MSG_DIVE
    if mutation == "msg_gate_dropped":
        dive = True
    surface = msg in (MSG_SURFACE_A, MSG_SURFACE_E)
    if mutation == "surface_gate_dropped":
        surface = False
    elif mutation == "msg_e_missed":
        surface = msg == MSG_SURFACE_A
    if not dive and not surface:
        return result(calls, word)

    if dive:
        if mutation != "flag_and_dropped":
            word &= FLAG_CLEAR
    elif mutation != "flag_or_dropped":
        word |= FLAG_SET

    helper = "and" if dive else "or"
    if mutation == "grid_helper_swapped":
        helper = "or" if dive else "and"
    for index, flag in enumerate((GRID_BIG, GRID_SMALL)):
        if index == 0:
            if mutation == "grid_first_dropped":
                continue
            if mutation == "grid_flag_wrong":
                flag = 0x2000
        else:
            if mutation == "grid_second_dropped":
                continue
            if mutation == "grid_flag_wrong":
                flag = 0x200
        if mutation == "read_order_swap":
            px, py = read_x(), read_y()
        else:
            py, px = read_y(), read_x()
        if mutation != "room_dropped":
            calls.append(("room", (rig.unit, rig.room)))
        pair = (py, px) if mutation == "grid_args_swapped" else (px, py)
        calls.append((f"grid_{helper}", (rig.room, pair[0], pair[1], flag)))

    width = WIDTH_DIVE if dive else WIDTH_SURFACE
    pattern = PATTERN_DIVE if dive else PATTERN_SURFACE
    if mutation == "width_wrong":
        width = WIDTH_SURFACE if dive else WIDTH_DIVE
    if mutation == "pattern_wrong":
        pattern = PATTERN_SURFACE if dive else PATTERN_DIVE
    if mutation != "width_dropped":
        calls.append(("width", (rig.unit, width)))
    if mutation != "pattern_dropped":
        calls.append(("pattern", (path, pattern)))

    calls.append(("draw", (rig.unit, particle)))
    if dive:
        run = particle == 0
        if mutation == "particle_gate_inverted":
            run = particle != 0
    else:
        run = particle != 0
        if mutation == "surface_gate_inverted":
            run = particle == 0
    if run:
        if dive:
            if mutation != "alloc_dropped":
                calls.append(("new", (rig.unit,)))
        if mutation != "fade_dropped":
            calls.append(("done", (rig.unit,)))
        value = 1 if dive else 0
        if mutation == "flag_value_wrong":
            value = 0 if dive else 1
        if mutation != "motion_flag_dropped":
            calls.append(("flag", (rig.unit, value)))
        vel = VEL_SURFACE if mutation == "vel_wrong" else (VEL_DIVE if dive else VEL_SURFACE)
        bounds = (0, 0, 0, 0) if mutation == "bounds_wrong" else (BOUNDS_DIVE if dive else BOUNDS_SURFACE)
        if mutation != "vel_dropped":
            calls.append(("vel", (rig.unit,) + vel))
        if mutation != "bounds_dropped":
            calls.append(("bounds", (rig.unit,) + bounds))
    return result(calls, word)


def result(calls, flags):
    """The observables the model expects of one run."""
    return {"calls": tuple(calls), "flags": flags}


class Rig:
    """The emulated game with a fake unit, path, room and particle; the unit
    and its helpers are answered from the case."""

    def __init__(self, exe):
        self.machine = machine = emu.Emu(exe)
        self.calls = []
        self.x = 0
        self.y = 0
        self.sx = 0
        self.sy = 0
        self.particle = 0
        self.unit = machine.alloc(0x200)
        self.path = machine.alloc(0x80)
        self.room = machine.alloc(0x80)
        self.have = machine.alloc(0x80)
        machine.hook(ROOM_AT, self.on_room, 1)
        machine.hook(GRID_AND, self.on_grid_and, 4)
        machine.hook(GRID_OR, self.on_grid_or, 4)
        machine.hook(PATH_WIDTH, self.on_width, 2)
        machine.hook(PATH_PATTERN, self.on_pattern, 2)
        machine.hook(PATH_GET_X, self.on_get_x, 1)
        machine.hook(PATH_GET_Y, self.on_get_y, 1)
        machine.hook(MOTION_DRAW, self.on_draw, 1)
        machine.hook(MOTION_NEW, self.on_new, 1)
        machine.hook(MOTION_DONE, self.on_done, 1)
        machine.hook(MOTION_FLAG, self.on_flag, 0)
        machine.hook(MOTION_VEL, self.on_vel, 5)
        machine.hook(MOTION_BOUNDS, self.on_bounds, 5)

    # ---- the hooked helpers -----------------------------------------
    def on_room(self, machine):
        self.calls.append(("room", (machine.arg(0), self.room)))
        return self.room

    def grid(self, machine, name):
        args = tuple(machine.arg(index) for index in range(4))
        self.calls.append((name, args))
        return 1

    def on_grid_and(self, machine):
        return self.grid(machine, "grid_and")

    def on_grid_or(self, machine):
        return self.grid(machine, "grid_or")

    def on_width(self, machine):
        self.calls.append(("width", (machine.arg(0), machine.arg(1))))
        return 1

    def on_pattern(self, machine):
        self.calls.append(("pattern", (machine.arg(0), machine.arg(1))))
        return 1

    def on_get_x(self, machine):
        self.calls.append(("getx", (machine.arg(0), self.x)))
        return self.x

    def on_get_y(self, machine):
        self.calls.append(("gety", (machine.arg(0), self.y)))
        return self.y

    def on_draw(self, machine):
        self.calls.append(("draw", (machine.arg(0), self.particle)))
        return self.particle

    def on_new(self, machine):
        self.calls.append(("new", (machine.arg(0),)))
        return self.have

    def on_done(self, machine):
        self.calls.append(("done", (machine.arg(0),)))
        return 1

    def on_flag(self, machine):
        unit = machine.mu.reg_read(UC_X86_REG_ECX)
        self.calls.append(("flag", (unit, machine.mu.reg_read(UC_X86_REG_EDX))))
        return 1

    def on_vel(self, machine):
        args = tuple(machine.arg(index) for index in range(5))
        self.calls.append(("vel", args))
        return 1

    def on_bounds(self, machine):
        args = tuple(machine.arg(index) for index in range(5))
        self.calls.append(("bounds", args))
        return 1

    # ---- one run ------------------------------------------------------
    def run(self, case):
        """One run of FUN_004afce0 with the case installed."""
        self.install(case)
        machine = self.machine
        machine.call(FUNC, regs={"eax": case[0], "esi": self.unit}, limit=LIMIT)
        eip = machine.mu.reg_read(UC_X86_REG_EIP)
        if eip != emu.RET_MAGIC:
            raise RuntimeError(f"FUN_{FUNC:08x} did not return: eip=0x{eip:08x}")
        esp = machine.mu.reg_read(UC_X86_REG_ESP)
        if esp != emu.STACK + emu.STACK_SIZE - 0x1000:
            raise RuntimeError(f"FUN_{FUNC:08x} left ESP at 0x{esp:08x}")
        return {"calls": tuple(self.calls),
                "flags": machine.r32(self.unit + UNIT_FLAGS)}

    def install(self, case):
        msg, unit_type, has_path, flags, x, y, sx, sy, particle = case
        machine = self.machine
        machine.mu.mem_write(emu.STACK + emu.STACK_SIZE - 0x4000, b"\0" * 0x4000)
        self.calls = []
        self.x = x
        self.y = y
        self.sx = sx
        self.sy = sy
        self.particle = particle
        machine.w32(self.unit + UNIT_TYPE, unit_type)
        machine.w32(self.unit + UNIT_PATH, self.path if has_path else 0)
        machine.w32(self.unit + UNIT_FLAGS, flags)
        machine.w32(self.path + PATH_X, sx)
        machine.w32(self.path + PATH_Y, sy)





def case(msg=MSG_DIVE, unit_type=0, has_path=1, flags=0, x=7, y=9, sx=11, sy=13,
         particle=0):
    return (msg, unit_type, has_path, flags, x, y, sx, sy, particle)


def fixed_cases():
    """The dive, both surface messages, an unrelated message, the type
    dispatch, a missing path and the two particle gates."""
    return [
        case(),                                                     # the dive
        case(msg=MSG_SURFACE_A),                                    # surface
        case(msg=MSG_SURFACE_E),                                    # surface, 0xe
        case(msg=0x1),                                              # nothing runs
        case(msg=0x1b),
        case(unit_type=2),                                          # static path
        case(unit_type=4),
        case(unit_type=5),
        case(unit_type=3),
        case(unit_type=6),
        case(has_path=0),                                           # no path
        case(unit_type=1, has_path=0, particle=0x1234),
        case(particle=0x1234),                                      # the dive returns
        case(msg=MSG_SURFACE_A, particle=0),                        # no particle
        case(msg=MSG_SURFACE_E, particle=0x1234, unit_type=4),
        case(msg=MSG_DIVE, flags=0xE, particle=0x1234),               # bits 0xe
        case(flags=0xFFFFFFF0, msg=MSG_SURFACE_A, particle=0x1234),
    ]


MUTATIONS = (
    "msg_gate_dropped", "surface_gate_dropped", "msg_e_missed",
    "flag_and_dropped", "flag_or_dropped", "static_types_wrong",
    "static_pair_swapped", "getx_skipped", "gety_skipped",
    "read_order_swap", "grid_helper_swapped", "grid_flag_wrong",
    "grid_first_dropped", "grid_second_dropped", "grid_args_swapped",
    "room_dropped", "width_wrong", "width_dropped", "pattern_wrong",
    "pattern_dropped", "particle_gate_inverted", "surface_gate_inverted",
    "alloc_dropped", "fade_dropped", "flag_value_wrong",
    "motion_flag_dropped", "vel_wrong", "bounds_wrong", "vel_dropped",
    "bounds_dropped",
)


def random_case(rng):
    """Random messages, unit types, paths, flags and particle answers.
    A static type gets a path: the static read has no null check."""
    unit_type = rng.choice((0, 1, 2, 2, 3, 4, 4, 5, 5, 6, 7))
    return case(
        msg=rng.choice((MSG_DIVE, MSG_DIVE, MSG_SURFACE_A, MSG_SURFACE_E,
                        0, 1, 4, 0xd, 0xf, 0x10, 0x1b, 0x1d)),
        unit_type=unit_type,
        has_path=1 if unit_type in STATIC_TYPES else rng.choice((0, 1, 1, 1)),
        flags=rng.choice((0, 0, 0xFFFFFFF1, 0xE, 0xFFFFFFF0, 0xFFFFFFFF,
                          rng.randrange(0, 1 << 32))),
        x=rng.randrange(0, 1 << 16),
        y=rng.randrange(0, 1 << 16),
        sx=rng.randrange(0, 1 << 16),
        sy=rng.randrange(0, 1 << 16),
        particle=rng.choice((0, 0, 0, 1, 0x1234, 0x7FFFFFFF)),
    )


def describe(key, got, want):
    """A short line naming the first difference of one observable."""
    if key == "calls":
        for index in range(max(len(got), len(want))):
            left = got[index] if index < len(got) else None
            right = want[index] if index < len(want) else None
            if left != right:
                return f"call {index}: got={left!r} want={right!r}"
    if isinstance(got, int) and isinstance(want, int):
        return f"got=0x{got:08x} want=0x{want:08x}"
    return f"got={got!r} want={want!r}"


def check(rig, seed, count, mutation=None):
    """Run the fixed cases then random ones; return a message on the first
    difference between the run and the model."""
    rng = random.Random(seed)
    cases = fixed_cases()
    while len(cases) < count:
        cases.append(random_case(rng))
    for number, spec in enumerate(cases):
        got = rig.run(spec)
        want = parse(spec, mutation, rig)
        for key in KEYS:
            if got[key] != want[key]:
                return (f"case {number} FUN_{FUNC:08x} inputs={spec!r} {key}: "
                        f"{describe(key, got[key], want[key])}")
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
    rig = Rig(str(exe))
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