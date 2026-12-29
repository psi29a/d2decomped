# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_0046cb40 (critter_stand) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python critter_stand.py --exe /path/to/game.exe --mutation-check

# gaps-runs: FUN_0046cb40

FUN_0046cb40 (`0x46cb40..0x46cbca`, naked ESI the unit, no stack arguments,
`RET`) is the critter stand of critters.md:43. It zeroes a seven-dword local
block at [EBP-0x1c]..[EBP-0x4], then reads the unit's position twice through the
same type test: types 2, 4 and 5 take the static path (`[ESI+0x2c]` then `+0xc`
for x and `+0x10` for y, with no null check), any other type takes the dynamic
one through `path_get_x` (FUN_006488c0) and `path_get_y` (FUN_00648900) when
`[ESI+0x2c]` is non-null and 0 when it is null. The x lands at [EBP-0x1c] and
the y at [EBP-0x18]; the other five dwords stay zero. The function then hands
that block to the client's monster unit-command handler: `LEA EDX,[EBP-0x1c];
PUSH EDX; MOV EDX,ESI; MOV ECX,7; CALL 0x4aff60`, so command 7 (NU "stop at x,
y", net-packets.md:81) with EDX the unit and one stack word pointing at the
position block whose first two words are the point.

The three callees are hooks answering scripted values and recording what they
were asked for, so the check is which position calls ran, in which order, with
which path, and the command word, the unit and the two position words the
handler receives. Fixed cases cover a type-2, -4 and -5 unit on the static path,
a type-0, -1 and -3 unit on the dynamic path, a dynamic unit whose path is null
(both coordinates 0), a static unit whose path is null (the null check reads
through it) and a type-3 unit at the `JLE` boundary; random cases re-roll the
type and whether the path is present. Each mutant below is caught by a fixed
case, so `--count 1` catches it too.

The reading: nine call sites in five critter think functions reach it —
FUN_0046d780 at 0x46d7d8 and 0x46d7f6, FUN_0046d660 at 0x46d6b1 and 0x46d6f9,
FUN_0046d070 at 0x46d0ec, FUN_0046d110 at 0x46d1c2, 0x46d20a and 0x46d259, and
FUN_0046d280 at 0x46d2f0 — each right after a countdown write through
`monster_data_list` (FUN_004ae110), which is the "wait N frames, stand" of
critters.md:43. The position idiom is the one collision.md:3528 and
unit_pos (0x620870) describe.

d2d has no counterpart: its critter AI issues the stop command directly.
"""
import argparse
import hashlib
import random
from pathlib import Path

import unicorn.x86_const as U

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x46CB40              # the stand itself: naked ESI the unit, plain RET
PATH_GET_X = 0x6488C0        # path_get_x(path): the word at path +2
PATH_GET_Y = 0x648900        # path_get_y(path): the word at path +6
HANDLER = 0x4AFF60           # the client's monster unit-command handler
COMMAND = 7                  # MOV ECX,0x7 at 0x4cbbba: NU "stop at x, y"

UNIT_BYTES = 0x30            # a unit block: the stand reads +0 (type) and +0x2c (path)
PATH_BYTES = 0x14            # a path block: static x at +0xc, static y at +0x10
CALL_LIMIT = 20000
SENTINEL = 0x5C              # what the rig fills the blocks with
STATIC_X = 0x1111            # a distinguishable static-path x
STATIC_Y = 0x2222            # a distinguishable static-path y
DYN_X = 0x3333               # what path_get_x answers
DYN_Y = 0x4444               # what path_get_y answers


class Fatal(Exception):
    """The run left the budget or faulted at an address the rig never made."""


class Rig:
    """One emulator; the unit, its path and every answer are rebuilt per case."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        self.events = []
        self.script = {}
        self.names = {}
        # game.exe reads absolute addresses below the image base, so the rig maps the
        # low page too: a null pointer there faults instead of reading a stale word.
        self.machine.mu.mem_map(0, 0x1000)
        for addr, fn, nstack in ((PATH_GET_X, self.on_get_x, 1), (PATH_GET_Y, self.on_get_y, 1),
                                 (HANDLER, self.on_handler, 1)):
            self.machine.hook(addr, fn, nstack)

    # ---- the hooks: each records one call and answers the scripted value ----

    def on_get_x(self, e):
        """path_get_x: the path whose x the stand is about to read."""
        path = self.name_of(e.arg(0))
        self.events.append(("get_x", path))
        return self.script["dyn_x"].get(path, 0)

    def on_get_y(self, e):
        """path_get_y: the path whose y the stand is about to read."""
        path = self.name_of(e.arg(0))
        self.events.append(("get_y", path))
        return self.script["dyn_y"].get(path, 0)

    def on_handler(self, e):
        """The monster unit-command handler: command, unit and the point.

        The hook fires at the stub slot the CALL at 0x4cbc2 lands on, before any of
        the handler's own code runs, so ECX still holds the command (7) and EDX the
        unit. EBP is the stand's frame pointer, which stays live across the call, so
        the point is read out of its local block at [EBP-0x1c] and [EBP-0x18].
        """
        mu = e.mu
        command = mu.reg_read(U.UC_X86_REG_ECX)
        unit = self.name_of(mu.reg_read(U.UC_X86_REG_EDX))
        # the one stack word the call pushed is the pointer to the point block
        block = e.arg(0)
        self.events.append(("handler", command, unit, e.r32(block), e.r32(block + 4)))
        return 0

    # ---- id lookup: every structure is materialized at a fixed address ----

    def name_of(self, addr):
        addr &= 0xFFFF_FFFF
        if addr == 0:
            return "null"
        for name, known in self.names.items():
            if known == addr:
                return name
        raise Fatal(f"address {addr:#x} was never allocated")

    # ---- materialization and the call ----

    def run_case(self, case):
        """Write the unit and its path, then call.

        The unit travels in ESI (naked); the function takes no stack arguments.
        """
        m = self.machine
        self.events = []
        self.script = {"dyn_x": {}, "dyn_y": {}}

        self.names = {"unit": m.alloc(UNIT_BYTES)}
        if case["has_path"]:
            self.names["path"] = m.alloc(PATH_BYTES)
        for name, addr in self.names.items():
            size = UNIT_BYTES if name == "unit" else PATH_BYTES
            m.mu.mem_write(addr, bytes([SENTINEL]) * size)

        unit = self.names["unit"]
        path = self.names.get("path", 0)
        m.w32(unit + 0x0, case["type"])
        m.w32(unit + 0x2C, path)
        if case["has_path"]:
            m.w32(path + 0xC, STATIC_X)
            m.w32(path + 0x10, STATIC_Y)
            self.script["dyn_x"]["path"] = DYN_X
            self.script["dyn_y"]["path"] = DYN_Y

        try:
            m.call(FUNC, regs={"esi": unit}, limit=CALL_LIMIT)
        except RuntimeError as error:
            raise Fatal(str(error)) from None
        if m.mu.reg_read(U.UC_X86_REG_EIP) != emu.RET_MAGIC:
            raise Fatal(f"FUN_{FUNC:08x} did not return within the budget")
        return tuple(self.events)


def fixed_cases():
    """The boundary cases; each one is a case a mutant has to survive on its own."""
    base = {"type": 1, "has_path": True, "seed": 0}

    def case_of(**kw):
        return {**base, **kw}

    return [
        # type 2: static path, x at +0xc and y at +0x10, no path_get_* calls
        case_of(type=2, has_path=True, seed=1),
        # type 4: static path
        case_of(type=4, has_path=True, seed=2),
        # type 5: static path (the JLE upper bound)
        case_of(type=5, has_path=True, seed=3),
        # type 0: dynamic path through path_get_x / path_get_y
        case_of(type=0, has_path=True, seed=4),
        # type 1: dynamic path (the JLE lower boundary at 3)
        case_of(type=1, has_path=True, seed=5),
        # type 3: dynamic path (CMP EAX,3 / JLE takes the dynamic branch)
        case_of(type=3, has_path=True, seed=6),
        # type 6: dynamic path with a null path record: both coordinates 0
        case_of(type=6, has_path=False, seed=7),
        # type 1 with a null path record: dynamic branch, no path, 0 and 0
        case_of(type=1, has_path=False, seed=8),
        # type 2 with a null path record: static branch reads through the null path
        case_of(type=2, has_path=False, seed=9),
    ]


def random_case(rng):
    """A unit of any type with or without a path record."""
    return {"type": rng.randrange(0, 8), "has_path": rng.random() < 0.6,
            "seed": rng.randrange(1 << 20)}


MUTATIONS = [
    "static_off_by_one",          # the static test uses < 2 instead of == 2 / <= 5
    "dynamic_when_static",        # types 2/4/5 wrongly take the dynamic path
    "static_x_wrong_field",       # the static x is read from +0x10 instead of +0xc
    "static_y_wrong_field",       # the static y is read from +0xc instead of +0x10
    "null_path_not_zero",         # a null dynamic path answers 1 instead of 0
    "command_wrong",              # the handler is handed a command other than 7
    "unit_wrong_register",        # the handler is handed 0 instead of the unit
    "block_offset",               # the position block pointer is off by one dword
]


def model(case, mutation=None):
    """What the real function leaves behind, read off the disassembly."""
    events = []
    has_path = case["has_path"]
    kind = case["type"]

    static = (kind == 2 or (3 < kind <= 5))
    if mutation == "static_off_by_one":
        static = (kind < 2 or kind > 5)
    if mutation == "dynamic_when_static":
        static = False

    if static:
        # the static path: x at +0xc, y at +0x10, no null check, no path_get_* calls.
        # A null path record makes both loads read the rig's low page, which game.exe
        # itself reads there, so they answer 0.
        x = STATIC_Y if mutation == "static_x_wrong_field" else STATIC_X
        y = STATIC_X if mutation == "static_y_wrong_field" else STATIC_Y
        if not has_path:
            x, y = 0, 0
    else:
        if has_path:
            events.append(("get_x", "path"))
            events.append(("get_y", "path"))
            x, y = DYN_X, DYN_Y
        else:
            x = 1 if mutation == "null_path_not_zero" else 0
            y = 0

    command = 6 if mutation == "command_wrong" else COMMAND
    unit = "null" if mutation == "unit_wrong_register" else "unit"
    # the handler is handed the pointer to the local block, and this oracle reads the
    # two words of the point out of it; block_offset hands it one dword further up,
    # which reads the y word as the first coordinate and a zero dword as the second.
    x, y = (y, 0) if mutation == "block_offset" else (x, y)
    events.append(("handler", command, unit, x, y))
    return tuple(events)


def check(want, got, number):
    """One difference between the model and what game.exe left behind."""
    if got != want:
        for index in range(min(len(want), len(got))):
            if want[index] != got[index]:
                return f"case {number} event {index} {got[index]!r} != expected {want[index]!r}"
        return f"case {number} {len(got)} events != expected {len(want)}: {got!r}"
    return None


def compare(rig, seed, count, mutation=None):
    """Runs the fixed and random cases on game.exe; returns the first difference or None."""
    rng = random.Random(seed)
    fixed = fixed_cases()
    for number in range(max(count, len(fixed))):
        case = dict(fixed[number] if number < len(fixed) else random_case(rng))
        got = rig.run_case(case)
        want = model(case, mutation)
        difference = check(want, got, number)
        if difference:
            return f"case {number} seed={case['seed']}: {difference}"
    return None


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path,
                        help="game.exe 1.14d (default: bin/game.exe in the data folder emu.py finds)")
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--count", type=int, default=24,
                        help="total cases, the fixed ones included")
    parser.add_argument("--mutation-check", action="store_true",
                        help="plant one defect per run and require the cases to catch it")
    args = parser.parse_args()

    exe = args.exe or Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != GAME_SHA256:
        raise SystemExit(f"{exe} is not the 1.14d game.exe this oracle was read from\n"
                         f"  sha256 {GAME_SHA256}")

    rig = Rig(exe)
    difference = compare(rig, args.seed, args.count)
    if difference:
        raise SystemExit(f"FAIL {difference}")
    print(f"ok: {max(args.count, len(fixed_cases()))} calls of FUN_{FUNC:08x} critter_stand")

    if args.mutation_check:
        for mutation in MUTATIONS:
            found = compare(rig, args.seed, args.count, mutation)
            if found is None:
                raise SystemExit(f"FAIL {mutation} survived every case")
            print(f"caught {mutation}: {found}")
        print("mutants ok")


if __name__ == "__main__":
    main()